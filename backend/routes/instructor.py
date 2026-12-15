"""
routes/instructor.py — Placement Writing Lab Instructor Cohort Console API

Provides RBAC-protected, tenant-scoped endpoints for placement leads & soft-skills trainers:
- Cohort summary (enrollment, starters %, revision completion %, baseline vs transfer scores)
- Intervention list (learners not started, missing revision, unscored, or low-scoring)
- Unscored & QA review queue
- Instructor score override with audit trail (sets review_status='instructor_verified')
- Calibration anchor samples (Beginner / Developing / Job-Ready)
- CSV outcome export (excluding unscored attempts from score averages)
"""

from __future__ import annotations

import csv
import io
import math
import os
from datetime import datetime
from typing import Optional

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from config import get_db
from middleware.auth_middleware import ensure_cohort_access, require_instructor
from models.schemas import InstructorOverrideRequest
from services.placement_evaluator import RUBRIC_DIMENSIONS, RUBRIC_VERSION

router = APIRouter()

# Calibration anchor samples for instructor rubric alignment (before marking a cohort)
CALIBRATION_SAMPLES = [
    {
        "band": "Job-Ready (8.5 / 10)",
        "task_id": "PL1_A",
        "task_title": "Status Update — Missing Port Shipment Data",
        "rubric_version": RUBRIC_VERSION,
        "sample_text": (
            "Hi Ankit, ahead of today's 4:00 PM dashboard refresh, shipment records for Chennai and "
            "Nhava Sheva ports are currently missing from the staging table. Other ports have loaded "
            "normally. I have asked Rohan in Data Engineering to audit the ingestion pipeline and "
            "confirm the cause by 2:30 PM. We do not have a fix ETA yet, so I will not adjust the "
            "refresh schedule until his check completes. I will send a go/no-go update at 2:45 PM. "
            "Please let me know if you want stakeholders alerted earlier."
        ),
        "rubric_scores": {"purpose": 9.0, "accuracy": 9.0, "clarity": 8.5, "tone": 8.5, "next_action": 8.5},
        "overall_score": 8.7,
        "rater_notes": "States known vs unknown cleanly, names owner (Rohan) and deadline (2:30 PM), avoids inventing an ETA, and specifies next update time.",
    },
    {
        "band": "Developing (6.2 / 10)",
        "task_id": "PL1_A",
        "task_title": "Status Update — Missing Port Shipment Data",
        "rubric_version": RUBRIC_VERSION,
        "sample_text": (
            "Hello Sir, I want to inform you that two ports data is not coming in the dashboard table "
            "before the 4 PM refresh. I have told Rohan from Data Engineering to check it and he will "
            "fix it soon. Because of this the dashboard may be delayed by 1 hour. I will update you "
            "once he replies. Thanks."
        ),
        "rubric_scores": {"purpose": 7.0, "accuracy": 4.5, "clarity": 6.5, "tone": 7.0, "next_action": 6.0},
        "overall_score": 6.2,
        "rater_notes": "Invents an unverified 1-hour delay estimate (factual fidelity penalty) and omits the specific 2:30 PM verification deadline and named ports.",
    },
    {
        "band": "Needs Coaching (3.8 / 10)",
        "task_id": "PL1_A",
        "task_title": "Status Update — Missing Port Shipment Data",
        "rubric_version": RUBRIC_VERSION,
        "sample_text": (
            "Hi, there is a data issue today in the staging table and some shipments are missing. "
            "The team is looking into it and we will resolve before evening. Please bear with us."
        ),
        "rubric_scores": {"purpose": 4.5, "accuracy": 3.5, "clarity": 4.0, "tone": 4.5, "next_action": 2.5},
        "overall_score": 3.8,
        "rater_notes": "Missing affected ports, owner, verification time, and concrete next update time; promises resolution 'before evening' without evidence.",
    },
]


LLM_INPUT_COST_USD_PER_1M = float(os.getenv("LLM_INPUT_COST_USD_PER_1M", "0.25"))
LLM_OUTPUT_COST_USD_PER_1M = float(os.getenv("LLM_OUTPUT_COST_USD_PER_1M", "1.50"))
USD_TO_INR_RATE = float(os.getenv("USD_TO_INR_RATE", "90.0"))


def _blind_alias_map(user_ids: list[str]) -> dict[str, str]:
    return {uid: f"Learner #{i:02d}" for i, uid in enumerate(sorted(set(user_ids)), start=1)}


def _compute_cost_telemetry(records: list[dict]) -> dict:
    costs_inr: list[float] = []
    for r in records:
        usage = r.get("token_usage")
        if not isinstance(usage, dict):
            continue
        in_tok = usage.get("input_tokens")
        out_tok = usage.get("output_tokens")
        if in_tok is None and out_tok is None:
            continue
        in_cost = (float(in_tok or 0) / 1_000_000.0) * LLM_INPUT_COST_USD_PER_1M
        out_cost = (float(out_tok or 0) / 1_000_000.0) * LLM_OUTPUT_COST_USD_PER_1M
        costs_inr.append((in_cost + out_cost) * USD_TO_INR_RATE)
    if not costs_inr:
        return {
            "evaluated_count": 0,
            "median_cost_inr": 0.0,
            "p95_cost_inr": 0.0,
            "total_cost_inr": 0.0,
        }
    costs_inr.sort()

    def _pct(p: float) -> float:
        pos = (len(costs_inr) - 1) * p
        lo = math.floor(pos)
        hi = math.ceil(pos)
        if lo == hi:
            return costs_inr[lo]
        return costs_inr[lo] + (costs_inr[hi] - costs_inr[lo]) * (pos - lo)

    return {
        "evaluated_count": len(costs_inr),
        "median_cost_inr": round(_pct(0.50), 4),
        "p95_cost_inr": round(_pct(0.95), 4),
        "total_cost_inr": round(sum(costs_inr), 4),
    }


def _is_scored(record: dict) -> bool:
    status = record.get("review_status")
    if status == "unscored":
        return False
    if record.get("overall_score") is None:
        return False
    if record.get("fallback_used") is True and status != "instructor_verified":
        return False
    return True


def _effective_score(record: dict) -> Optional[float]:
    if not _is_scored(record):
        return None
    override = record.get("instructor_override")
    if isinstance(override, dict) and override.get("overall_score") is not None:
        return float(override["overall_score"])
    return float(record["overall_score"])


@router.get("/cohort-summary")
async def get_cohort_summary(
    cohort_id: Optional[str] = Query(default=None),
    user=Depends(require_instructor),
):
    """High-level cohort outcome metrics (excludes unscored attempts from averages)."""
    db = get_db()
    scoped_cohort = ensure_cohort_access(user, cohort_id)

    learners = await db.users.find(
        {"cohort_id": scoped_cohort, "app_role": {"$in": ["learner", None]}},
        {"_id": 1, "name": 1, "email": 1},
    ).to_list(length=500)
    learner_ids = [str(u["_id"]) for u in learners]

    records = []
    if learner_ids:
        records = await db.practice_records.find(
            {"user_id": {"$in": learner_ids}}
        ).sort("submitted_at", -1).to_list(length=5000)

    starters = {r["user_id"] for r in records}
    revisions_by_user = {}
    unscored_count = 0
    baseline_scores = []
    transfer_scores = []
    baseline_by_user: dict[str, list[float]] = {}
    transfer_by_user: dict[str, list[float]] = {}
    scored_all = []

    for r in records:
        uid = r["user_id"]
        if r.get("attempt_stage") == "revision" or r.get("parent_submission_id") or r.get("attempt_number", 1) >= 2:
            revisions_by_user[uid] = revisions_by_user.get(uid, 0) + 1

        if not _is_scored(r):
            unscored_count += 1
            continue

        eff = _effective_score(r)
        if eff is None:
            continue
        scored_all.append(eff)
        if r.get("task_id") == "PL1_A" or r.get("pair_role") == "baseline_a":
            baseline_scores.append(eff)
            baseline_by_user.setdefault(uid, []).append(eff)
        elif r.get("task_id") == "PL1_B" or r.get("pair_role") == "transfer_b":
            transfer_scores.append(eff)
            transfer_by_user.setdefault(uid, []).append(eff)

    enrolled = len(learner_ids)
    starters_pct = round((len(starters) / enrolled * 100), 1) if enrolled else 0.0
    two_loop_completers = sum(1 for c in revisions_by_user.values() if c >= 2)
    revision_pct = round((two_loop_completers / len(starters) * 100), 1) if starters else 0.0

    paired_users = sorted(set(baseline_by_user) & set(transfer_by_user))
    paired_count = len(paired_users)
    if paired_count:
        paired_b_vals = [sum(baseline_by_user[u]) / len(baseline_by_user[u]) for u in paired_users]
        paired_t_vals = [sum(transfer_by_user[u]) / len(transfer_by_user[u]) for u in paired_users]
        paired_baseline_avg = round(sum(paired_b_vals) / paired_count, 2)
        paired_transfer_avg = round(sum(paired_t_vals) / paired_count, 2)
        paired_uplift_delta = round(paired_transfer_avg - paired_baseline_avg, 2)
    else:
        paired_baseline_avg = None
        paired_transfer_avg = None
        paired_uplift_delta = None

    cost_telemetry = _compute_cost_telemetry(records)

    return {
        "cohort_id": scoped_cohort,
        "enrolled_learners": enrolled,
        "active_starters": len(starters),
        "starters_pct": starters_pct,
        "revision_loop_completers": two_loop_completers,
        "revision_completion_pct": revision_pct,
        "total_submissions": len(records),
        "scored_submissions": len(scored_all),
        "unscored_queue_count": unscored_count,
        "avg_scored_overall": round(sum(scored_all) / len(scored_all), 2) if scored_all else None,
        "baseline_unaided_avg": round(sum(baseline_scores) / len(baseline_scores), 2) if baseline_scores else None,
        "transfer_unaided_avg": round(sum(transfer_scores) / len(transfer_scores), 2) if transfer_scores else None,
        "paired_learners_count": paired_count,
        "paired_baseline_avg": paired_baseline_avg,
        "paired_transfer_avg": paired_transfer_avg,
        "paired_uplift_delta": paired_uplift_delta,
        "cost_telemetry": cost_telemetry,
        "rubric_version": RUBRIC_VERSION,
    }


@router.get("/interventions")
async def get_interventions(
    cohort_id: Optional[str] = Query(default=None),
    user=Depends(require_instructor),
):
    """Actionable intervention list showing which learners need trainer attention and why."""
    db = get_db()
    scoped_cohort = ensure_cohort_access(user, cohort_id)

    learners = await db.users.find(
        {"cohort_id": scoped_cohort, "app_role": {"$in": ["learner", None]}},
        {"_id": 1, "name": 1, "email": 1, "last_login": 1},
    ).to_list(length=500)

    learner_ids = [str(u["_id"]) for u in learners]
    records = []
    if learner_ids:
        records = await db.practice_records.find(
            {"user_id": {"$in": learner_ids}}
        ).sort("submitted_at", -1).to_list(length=5000)

    by_user = {uid: [] for uid in learner_ids}
    for r in records:
        if r["user_id"] in by_user:
            by_user[r["user_id"]].append(r)

    interventions = []
    for u in learners:
        uid = str(u["_id"])
        u_recs = by_user.get(uid, [])
        scored = [r for r in u_recs if _is_scored(r)]
        unscored = [r for r in u_recs if not _is_scored(r)]
        revisions = [
            r for r in u_recs
            if r.get("attempt_stage") == "revision" or r.get("parent_submission_id") or r.get("attempt_number", 1) >= 2
        ]
        avg_score = round(sum(_effective_score(r) for r in scored) / len(scored), 1) if scored else None

        flags = []
        priority = 3
        if not u_recs:
            flags.append("Not started")
            priority = 1
        else:
            if unscored:
                flags.append(f"{len(unscored)} unscored submission(s) pending review")
                priority = min(priority, 1)
            if avg_score is not None and avg_score < 6.0:
                flags.append(f"Low rubric average ({avg_score}/10)")
                priority = min(priority, 1)
            if len(revisions) == 0:
                flags.append("No revision submitted yet")
                priority = min(priority, 2)

        interventions.append({
            "learner_id": uid,
            "name": u.get("name", "Learner"),
            "email": u.get("email", ""),
            "total_submissions": len(u_recs),
            "revision_count": len(revisions),
            "unscored_count": len(unscored),
            "avg_score": avg_score,
            "flags": flags or ["On track"],
            "needs_attention": len(flags) > 0,
            "priority": priority,
            "last_submission_at": (
                u_recs[0]["submitted_at"].isoformat()
                if u_recs and hasattr(u_recs[0].get("submitted_at"), "isoformat")
                else None
            ),
        })

    interventions.sort(key=lambda x: (x["priority"], x["avg_score"] if x["avg_score"] is not None else -1))
    return {"cohort_id": scoped_cohort, "interventions": interventions}


@router.get("/unscored-queue")
async def get_unscored_queue(
    cohort_id: Optional[str] = Query(default=None),
    include_scored: bool = Query(default=False),
    blind: bool = Query(default=False),
    user=Depends(require_instructor),
):
    """Fetch submissions needing instructor review or available for override."""
    db = get_db()
    scoped_cohort = ensure_cohort_access(user, cohort_id)

    learners = await db.users.find(
        {"cohort_id": scoped_cohort, "app_role": {"$in": ["learner", None]}},
        {"_id": 1, "name": 1, "email": 1},
    ).to_list(length=500)
    learner_map = {str(u["_id"]): u for u in learners}
    learner_ids = list(learner_map.keys())

    query = {"user_id": {"$in": learner_ids}}
    if not include_scored:
        query["$or"] = [
            {"review_status": "unscored"},
            {"overall_score": None},
            {"fallback_used": True, "review_status": {"$ne": "instructor_verified"}},
        ]

    docs = await db.practice_records.find(query).sort("submitted_at", -1).limit(200).to_list(length=200)
    alias_map = _blind_alias_map([d["user_id"] for d in docs]) if blind else {}
    items = []
    for d in docs:
        learner = learner_map.get(d["user_id"], {})
        items.append({
            "submission_id": str(d["_id"]),
            "learner_id": d["user_id"],
            "learner_name": alias_map.get(d["user_id"], "Learner #00") if blind else learner.get("name", "Learner"),
            "learner_email": "redacted" if blind else learner.get("email", ""),
            "task_id": d.get("task_id"),
            "task_type": d.get("task_type"),
            "task_prompt": d.get("task_prompt", ""),
            "task_mode": d.get("task_mode") or d.get("mode"),
            "attempt_stage": d.get("attempt_stage", "draft"),
            "attempt_number": d.get("attempt_number", 1),
            "submitted_text": d.get("submitted_text", ""),
            "word_count": d.get("word_count", 0),
            "review_status": d.get("review_status", "unscored" if d.get("fallback_used") else "scored"),
            "overall_score": _effective_score(d),
            "rubric_scores": (d.get("instructor_override") or {}).get("rubric_scores")
            or d.get("rubric_scores")
            or d.get("analysis", {}).get("category_scores", {}),
            "rubric_version": d.get("rubric_version", RUBRIC_VERSION),
            "model_name": d.get("model_name"),
            "provider": d.get("provider"),
            "evaluation_error": d.get("evaluation_error"),
            "override_reason": d.get("override_reason"),
            "instructor_comment": (d.get("instructor_override") or {}).get("comment", ""),
            "submitted_at": d["submitted_at"].isoformat() if hasattr(d.get("submitted_at"), "isoformat") else None,
        })

    return {"cohort_id": scoped_cohort, "queue": items, "count": len(items)}


@router.post("/submissions/{submission_id}/override")
async def override_submission_score(
    submission_id: str,
    data: InstructorOverrideRequest,
    user=Depends(require_instructor),
):
    """Instructor score override with full audit trail; marks attempt instructor_verified."""
    db = get_db()
    try:
        oid = ObjectId(submission_id)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="Invalid submission ID.")

    record = await db.practice_records.find_one({"_id": oid})
    if not record:
        raise HTTPException(status_code=404, detail="Submission not found.")

    # Verify tenant cohort access
    learner = await db.users.find_one({"_id": ObjectId(record["user_id"])}, {"cohort_id": 1})
    target_cohort = record.get("cohort_id") or (learner.get("cohort_id") if learner else "default-pilot")
    ensure_cohort_access(user, target_cohort)

    clean_rubric = {}
    if data.rubric_scores:
        for dim in RUBRIC_DIMENSIONS:
            if dim in data.rubric_scores:
                val = float(data.rubric_scores[dim])
                if not (0.0 <= val <= 10.0):
                    raise HTTPException(status_code=400, detail=f"Rubric score for '{dim}' must be 0..10.")
                clean_rubric[dim] = round(val, 1)

    now = datetime.utcnow()
    override_payload = {
        "overall_score": round(float(data.overall_score), 1),
        "rubric_scores": clean_rubric,
        "comment": data.instructor_comment.strip(),
        "overridden_by": user["email"],
        "overridden_by_id": user["id"],
        "overridden_at": now,
    }

    await db.practice_records.update_one(
        {"_id": oid},
        {
            "$set": {
                "review_status": "instructor_verified",
                "overall_score": override_payload["overall_score"],
                "rubric_scores": clean_rubric or record.get("rubric_scores"),
                "instructor_override": override_payload,
                "overridden_by": user["email"],
                "override_reason": data.override_reason.strip(),
                "fallback_used": False,
            }
        },
    )

    return {
        "submission_id": submission_id,
        "review_status": "instructor_verified",
        "overall_score": override_payload["overall_score"],
        "rubric_scores": clean_rubric,
        "overridden_by": user["email"],
        "override_reason": data.override_reason.strip(),
        "overridden_at": now.isoformat(),
    }


@router.get("/calibration-samples")
async def get_calibration_samples(user=Depends(require_instructor)):
    """Return benchmark anchor scripts across proficiency bands for instructor calibration."""
    return {"rubric_version": RUBRIC_VERSION, "dimensions": list(RUBRIC_DIMENSIONS), "samples": CALIBRATION_SAMPLES}


@router.get("/export.csv")
async def export_cohort_csv(
    cohort_id: Optional[str] = Query(default=None),
    blind: bool = Query(default=False),
    user=Depends(require_instructor),
):
    """Export cohort writing outcomes as a clean CSV for placement leads."""
    db = get_db()
    scoped_cohort = ensure_cohort_access(user, cohort_id)

    learners = await db.users.find(
        {"cohort_id": scoped_cohort, "app_role": {"$in": ["learner", None]}},
        {"_id": 1, "name": 1, "email": 1},
    ).to_list(length=500)
    learner_map = {str(u["_id"]): u for u in learners}
    learner_ids = list(learner_map.keys())

    docs = []
    if learner_ids:
        docs = await db.practice_records.find(
            {"user_id": {"$in": learner_ids}}
        ).sort("submitted_at", -1).to_list(length=5000)

    alias_map = _blind_alias_map([d["user_id"] for d in docs]) if blind else {}

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "cohort_id",
        "learner_name",
        "learner_email",
        "submission_id",
        "task_id",
        "task_mode",
        "attempt_stage",
        "attempt_number",
        "word_count",
        "review_status",
        "rubric_version",
        "model_name",
        "overall_score",
        "purpose",
        "accuracy",
        "clarity",
        "tone",
        "next_action",
        "instructor_overridden",
        "override_reason",
        "instructor_comment",
        "overridden_by",
        "overridden_at",
        "submitted_at",
    ])

    for d in docs:
        learner = learner_map.get(d["user_id"], {})
        scored = _is_scored(d)
        eff = _effective_score(d)
        ov = d.get("instructor_override") if isinstance(d.get("instructor_override"), dict) else {}
        ov_at = ov.get("overridden_at")
        ov_at_str = ov_at.isoformat() if hasattr(ov_at, "isoformat") else (ov_at or "")
        rubric = (
            ov.get("rubric_scores")
            or d.get("rubric_scores")
            or d.get("analysis", {}).get("category_scores", {})
        ) if scored else {}

        writer.writerow([
            scoped_cohort,
            alias_map.get(d["user_id"], "Learner #00") if blind else learner.get("name", ""),
            "redacted" if blind else learner.get("email", ""),
            str(d["_id"]),
            d.get("task_id", ""),
            d.get("task_mode") or d.get("mode", ""),
            d.get("attempt_stage", "draft"),
            d.get("attempt_number", 1),
            d.get("word_count", 0),
            d.get("review_status", "scored" if scored else "unscored"),
            d.get("rubric_version", RUBRIC_VERSION),
            d.get("model_name") or "",
            eff if eff is not None else "",
            rubric.get("purpose", ""),
            rubric.get("accuracy", ""),
            rubric.get("clarity", ""),
            rubric.get("tone", ""),
            rubric.get("next_action", ""),
            "yes" if ov else "no",
            d.get("override_reason") or "",
            ov.get("comment") or "",
            ov.get("overridden_by") or d.get("overridden_by") or "",
            ov_at_str,
            d["submitted_at"].isoformat() if hasattr(d.get("submitted_at"), "isoformat") else "",
        ])

    buf.seek(0)
    filename = f"writewisely-cohort-{scoped_cohort}{'-blind' if blind else ''}.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
