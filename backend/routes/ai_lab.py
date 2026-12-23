from __future__ import annotations
import hashlib
import json
"""
routes/ai_lab.py — AI Communication Lab (Context Studio & Output Verification) Routes.

Strictly isolated from Placement Writing Lab (`practice_records`):
- Stores attempts in `ai_lab_attempts`, runs in `ai_lab_runs`, patterns in `ai_lab_patterns`,
  and learner role interests in `learning_interests`.
- Role-track interests NEVER affect authoritative `app_role` RBAC permissions.
- Enforces separate atomic budget envelope (`scope="ai_communication_lab"`) with idempotency keys.
"""


from datetime import datetime
from typing import Optional

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from config import get_db
from middleware.auth_middleware import get_current_user
from services.ai_lab_service import (
    AI_LAB_MAX_RUNS_PER_COHORT,
    AI_LAB_MAX_RUNS_PER_LEARNER,
    AVAILABLE_ROLE_TRACKS,
    assemble_context_snapshot,
    compute_run_diff,
    evaluate_output_checks,
    evaluate_prediction_check,
    get_mission_raw,
    load_missions,
    run_ai_lab_model,
    sanitize_card_ids,
    score_learner_attempt,
    to_public_mission_dto,
)
from services.budget_service import reserve_provider_budget

router = APIRouter()


class InterestsUpdateRequest(BaseModel):
    selected_role_track_ids: list[str] = Field(default_factory=lambda: ["student_placement"], max_length=6)
    goal_note: str = Field(default="", max_length=300)


class CreateAttemptRequest(BaseModel):
    mission_id: str = Field(..., min_length=2, max_length=64)
    prompt_text: str = Field(default="", max_length=4000)
    selected_card_ids: list[str] = Field(default_factory=list, max_length=20)
    predicted_failure: str = Field(default="", max_length=600)


class ExecuteRunRequest(BaseModel):
    prompt_text: str = Field(..., min_length=1, max_length=4000)
    selected_card_ids: list[str] = Field(default_factory=list, max_length=20)
    predicted_failure: str = Field(default="", max_length=600)
    run_label: str = Field(default="A", max_length=16)
    idempotency_key: Optional[str] = Field(default=None, max_length=128)


class SubmitAttemptRequest(BaseModel):
    prompt_text: str = Field(..., min_length=1, max_length=4000)
    selected_card_ids: list[str] = Field(default_factory=list, max_length=20)
    predicted_failure: str = Field(default="", max_length=600)
    critique_text: str = Field(..., min_length=5, max_length=3000)
    final_note_text: str = Field(..., min_length=10, max_length=3000)
    run_id: Optional[str] = Field(default=None, max_length=64)


class SavePatternRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=120)
    template_text: str = Field(..., min_length=10, max_length=4000)
    when_not_to_use: str = Field(default="", max_length=600)
    required_sources_note: str = Field(default="", max_length=400)
    mission_id: Optional[str] = Field(default=None, max_length=64)


def _serialize_run(doc: dict) -> dict:
    return {
        "run_id": str(doc["_id"]),
        "attempt_id": doc.get("attempt_id"),
        "run_label": doc.get("run_label", "A"),
        "prompt_text": doc.get("prompt_text", ""),
        "selected_card_ids": doc.get("selected_card_ids", []),
        "predicted_failure": doc.get("predicted_failure", ""),
        "context_snapshot_hash": doc.get("context_snapshot_hash", ""),
        "context_tokens": doc.get("context_tokens", 0),
        "output_tokens": doc.get("output_tokens", 0),
        "output_text": doc.get("output_text", ""),
        "provider_mode": doc.get("provider_mode", "illustrative_simulation"),
        "model_name": doc.get("model_name", ""),
        "is_illustrative": bool(doc.get("is_illustrative", True)),
        "illustrative_notice": doc.get("illustrative_notice", ""),
        "output_checks": doc.get("output_checks", []),
        "prediction_check": evaluate_prediction_check(
            doc.get("predicted_failure", ""),
            doc.get("output_checks", []),
        ),
        "created_at": doc["created_at"].isoformat() if hasattr(doc.get("created_at"), "isoformat") else doc.get("created_at"),
    }


def _serialize_attempt(doc: dict) -> dict:
    return {
        "attempt_id": str(doc["_id"]),
        "mission_id": doc.get("mission_id"),
        "mission_version": doc.get("mission_version", "1.0"),
        "status": doc.get("status", "in_progress"),
        "prompt_text": doc.get("prompt_text", ""),
        "selected_card_ids": doc.get("selected_card_ids", []),
        "predicted_failure": doc.get("predicted_failure", ""),
        "critique_text": doc.get("critique_text", ""),
        "final_note_text": doc.get("final_note_text", ""),
        "evaluation": doc.get("evaluation"),
        "updated_at": doc["updated_at"].isoformat() if hasattr(doc.get("updated_at"), "isoformat") else doc.get("updated_at"),
        "submitted_run_id": doc.get("submitted_run_id"),
        "context_snapshot_hash": doc.get("context_snapshot_hash"),
        "instructor_review": doc.get("instructor_review"),
        "submitted_at": doc["submitted_at"].isoformat() if hasattr(doc.get("submitted_at"), "isoformat") else doc.get("submitted_at"),
    }


@router.get("/interests")
async def get_learning_interests(user=Depends(get_current_user)):
    db = get_db()
    doc = await db.learning_interests.find_one({"user_id": user["id"]})
    return {
        "selected_role_track_ids": (doc or {}).get("selected_role_track_ids", ["student_placement"]),
        "goal_note": (doc or {}).get("goal_note", ""),
        "available_tracks": AVAILABLE_ROLE_TRACKS,
        "authoritative_app_role": user.get("app_role", "learner"),
    }


@router.put("/interests")
async def update_learning_interests(data: InterestsUpdateRequest, user=Depends(get_current_user)):
    """Save learner role-track interests (strictly separate from app_role RBAC)."""
    db = get_db()
    valid_ids = {t["id"] for t in AVAILABLE_ROLE_TRACKS}
    cleaned = [tid for tid in data.selected_role_track_ids if tid in valid_ids]
    if not cleaned:
        cleaned = ["student_placement"]
    await db.learning_interests.update_one(
        {"user_id": user["id"]},
        {
            "$set": {
                "user_id": user["id"],
                "selected_role_track_ids": cleaned,
                "goal_note": data.goal_note.strip(),
                "updated_at": datetime.utcnow(),
            }
        },
        upsert=True,
    )
    return {
        "selected_role_track_ids": cleaned,
        "goal_note": data.goal_note.strip(),
        "authoritative_app_role": user.get("app_role", "learner"),
    }


@router.get("/missions")
async def list_missions(user=Depends(get_current_user)):
    db = get_db()
    user_id = user["id"]
    used_runs = await db.provider_invocations.count_documents(
        {"user_id": user_id, "scope": "ai_communication_lab"}
    )
    remaining_runs = max(0, AI_LAB_MAX_RUNS_PER_LEARNER - used_runs)

    attempts = await db.ai_lab_attempts.find({"user_id": user_id}).sort("updated_at", -1).to_list(length=50)
    latest_by_mission: dict[str, dict] = {}
    for a in attempts:
        mid = a.get("mission_id")
        if mid and mid not in latest_by_mission:
            latest_by_mission[mid] = a

    items = []
    for m in load_missions():
        dto = to_public_mission_dto(m)
        latest = latest_by_mission.get(m["mission_id"])
        dto["status"] = latest.get("status", "not_started") if latest else "not_started"
        dto["latest_attempt_id"] = str(latest["_id"]) if latest else None
        dto["latest_score_100"] = (
            latest.get("evaluation", {}).get("learner_capability", {}).get("weighted_score_100")
            if latest and isinstance(latest.get("evaluation"), dict)
            else None
        )
        items.append(dto)

    return {
        "missions": items,
        "remaining_runs": remaining_runs,
        "max_runs": AI_LAB_MAX_RUNS_PER_LEARNER,
    }


@router.get("/missions/{mission_id}")
async def get_mission_detail(mission_id: str, user=Depends(get_current_user)):
    db = get_db()
    mission = get_mission_raw(mission_id)
    if not mission:
        raise HTTPException(status_code=404, detail="AI Communication Lab mission not found")

    user_id = user["id"]
    used_runs = await db.provider_invocations.count_documents(
        {"user_id": user_id, "scope": "ai_communication_lab"}
    )
    remaining_runs = max(0, AI_LAB_MAX_RUNS_PER_LEARNER - used_runs)

    latest_attempt = await db.ai_lab_attempts.find_one(
        {"user_id": user_id, "mission_id": mission_id},
        sort=[("updated_at", -1)],
    )
    runs = []
    if latest_attempt:
        run_docs = await db.ai_lab_runs.find(
            {"user_id": user_id, "attempt_id": str(latest_attempt["_id"])}
        ).sort("created_at", 1).to_list(length=20)
        runs = [_serialize_run(r) for r in run_docs]

    latest_diff = compute_run_diff(runs[0], runs[-1]) if len(runs) >= 2 else None
    return {
        "mission": to_public_mission_dto(mission),
        "attempt": _serialize_attempt(latest_attempt) if latest_attempt else None,
        "runs": runs,
        "latest_diff": latest_diff,
        "remaining_runs": remaining_runs,
        "max_runs": AI_LAB_MAX_RUNS_PER_LEARNER,
    }


@router.post("/attempts")
async def create_or_save_attempt(data: CreateAttemptRequest, user=Depends(get_current_user)):
    db = get_db()
    mission = get_mission_raw(data.mission_id)
    if not mission:
        raise HTTPException(status_code=404, detail="AI Communication Lab mission not found")

    now = datetime.utcnow()
    doc = {
        "user_id": user["id"],
        "cohort_id": user.get("cohort_id", "default-pilot"),
        "mission_id": mission["mission_id"],
        "mission_version": mission.get("version", "1.0"),
        "status": "in_progress",
        "prompt_text": data.prompt_text,
        "selected_card_ids": sanitize_card_ids(mission, data.selected_card_ids),
        "predicted_failure": data.predicted_failure,
        "critique_text": "",
        "final_note_text": "",
        "evaluation": None,
        "created_at": now,
        "updated_at": now,
    }
    res = await db.ai_lab_attempts.insert_one(doc)
    doc["_id"] = res.inserted_id
    return {"attempt": _serialize_attempt(doc)}


@router.post("/attempts/{attempt_id}/runs")
async def execute_attempt_run(attempt_id: str, data: ExecuteRunRequest, user=Depends(get_current_user)):
    db = get_db()
    try:
        oid = ObjectId(attempt_id)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="Invalid attempt_id")

    attempt = await db.ai_lab_attempts.find_one({"_id": oid, "user_id": user["id"]})
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found")
    if attempt.get("status") == "submitted":
        raise HTTPException(
            status_code=409,
            detail="Attempt is already submitted and immutable. Start a new attempt to run further simulations.",
        )

    mission = get_mission_raw(attempt["mission_id"])
    if not mission:
        raise HTTPException(status_code=404, detail="Mission not found")

    snapshot = assemble_context_snapshot(mission, data.selected_card_ids)
    request_hash = hashlib.sha256(
        json.dumps(
            {
                "mission_id": mission["mission_id"],
                "prompt_text": data.prompt_text.strip(),
                "selected_card_ids": snapshot["selected_card_ids"],
                "run_label": (data.run_label or "A").strip()[:16],
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    # Idempotency check before budget reservation
    if data.idempotency_key:
        existing_run = await db.ai_lab_runs.find_one(
            {
                "user_id": user["id"],
                "attempt_id": attempt_id,
                "idempotency_key": data.idempotency_key,
            }
        )
        if existing_run:
            if existing_run.get("request_hash") and existing_run.get("request_hash") != request_hash:
                raise HTTPException(
                    status_code=409,
                    detail="Idempotency key already used with a different request payload.",
                )
            used_runs = await db.provider_invocations.count_documents(
                {"user_id": user["id"], "scope": "ai_communication_lab"}
            )
            return {
                "run": _serialize_run(existing_run),
                "reused": True,
                "remaining_runs": max(0, AI_LAB_MAX_RUNS_PER_LEARNER - used_runs),
            }

    # Atomically reserve AI Communication Lab run slot with in-flight lease
    reservation = await reserve_provider_budget(
        db,
        user_id=user["id"],
        cohort_id=user.get("cohort_id", "default-pilot"),
        scope="ai_communication_lab",
        task_id=mission["mission_id"],
        max_learner_calls=AI_LAB_MAX_RUNS_PER_LEARNER,
        max_cohort_calls=AI_LAB_MAX_RUNS_PER_COHORT,
        idempotency_key=f"{attempt_id}:{data.idempotency_key}" if data.idempotency_key else None,
        request_hash=request_hash,
    )

    if reservation.get("reused") and data.idempotency_key:
        existing_run = await db.ai_lab_runs.find_one(
            {
                "user_id": user["id"],
                "attempt_id": attempt_id,
                "idempotency_key": data.idempotency_key,
            }
        )
        if existing_run:
            return {
                "run": _serialize_run(existing_run),
                "reused": True,
                "remaining_runs": max(0, AI_LAB_MAX_RUNS_PER_LEARNER - reservation["learner_used"]),
            }

    try:
        sim = await run_ai_lab_model(mission, data.prompt_text, snapshot)
    except Exception:
        await db.provider_invocations.update_one(
            {"_id": reservation["invocation_id"]},
            {"$set": {"status": "failed", "failed_at": datetime.utcnow()}},
        )
        raise

    checks = evaluate_output_checks(mission, sim["output_text"])

    now = datetime.utcnow()
    run_doc = {
        "user_id": user["id"],
        "cohort_id": user.get("cohort_id", "default-pilot"),
        "attempt_id": attempt_id,
        "mission_id": mission["mission_id"],
        "mission_version": str(mission.get("version", "1.0")),
        "status": "completed",
        "run_label": (data.run_label or "A").strip()[:16],
        "prompt_text": data.prompt_text,
        "selected_card_ids": snapshot["selected_card_ids"],
        "predicted_failure": data.predicted_failure,
        "context_snapshot_hash": snapshot["snapshot_hash"],
        "assembled_context": {
            "context_text": snapshot["context_text"],
            "selected_cards": snapshot["selected_cards"],
            "estimated_tokens": snapshot["estimated_tokens"],
        },
        "context_tokens": snapshot["estimated_tokens"],
        "output_tokens": sim["output_tokens"],
        "output_text": sim["output_text"],
        "provider_mode": sim["provider_mode"],
        "model_name": sim["model_name"],
        "is_illustrative": sim["is_illustrative"],
        "illustrative_notice": sim["illustrative_notice"],
        "output_checks": checks,
        "idempotency_key": data.idempotency_key,
        "request_hash": request_hash,
        "invocation_id": str(reservation["invocation_id"]),
        "created_at": now,
    }
    ins = await db.ai_lab_runs.insert_one(run_doc)
    run_doc["_id"] = ins.inserted_id

    await db.provider_invocations.update_one(
        {"_id": reservation["invocation_id"]},
        {
            "$set": {
                "status": "completed",
                "provider_mode": sim["provider_mode"],
                "model_name": sim["model_name"],
                "context_tokens": snapshot["estimated_tokens"],
                "output_tokens": sim["output_tokens"],
                "completed_at": now,
            }
        },
    )

    await db.ai_lab_attempts.update_one(
        {"_id": oid},
        {
            "$set": {
                "prompt_text": data.prompt_text,
                "selected_card_ids": snapshot["selected_card_ids"],
                "predicted_failure": data.predicted_failure,
                "updated_at": now,
            }
        },
    )

    all_runs = await db.ai_lab_runs.find(
        {"user_id": user["id"], "attempt_id": attempt_id}
    ).sort("created_at", 1).to_list(length=20)
    serialized_runs = [_serialize_run(r) for r in all_runs]
    latest_diff = compute_run_diff(serialized_runs[0], serialized_runs[-1]) if len(serialized_runs) >= 2 else None

    remaining_runs = max(0, AI_LAB_MAX_RUNS_PER_LEARNER - reservation["learner_used"])
    return {
        "run": _serialize_run(run_doc),
        "latest_diff": latest_diff,
        "reused": False,
        "remaining_runs": remaining_runs,
    }


@router.post("/attempts/{attempt_id}/submit")
async def submit_attempt(attempt_id: str, data: SubmitAttemptRequest, user=Depends(get_current_user)):
    db = get_db()
    try:
        oid = ObjectId(attempt_id)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="Invalid attempt_id")

    attempt = await db.ai_lab_attempts.find_one({"_id": oid, "user_id": user["id"]})
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found")
    if attempt.get("status") == "submitted":
        raise HTTPException(
            status_code=409,
            detail="Attempt is already submitted and immutable. Start a new attempt to revise.",
        )

    mission = get_mission_raw(attempt["mission_id"])
    if not mission:
        raise HTTPException(status_code=404, detail="Mission not found")

    all_runs = await db.ai_lab_runs.find(
        {"user_id": user["id"], "attempt_id": attempt_id}
    ).sort("created_at", -1).to_list(length=50)
    run_count = len(all_runs)
    if run_count < 1:
        raise HTTPException(
            status_code=400,
            detail="Run at least Version A in Step 2 before submitting so you verify actual model output.",
        )

    selected_run = None
    if data.run_id:
        try:
            run_oid = ObjectId(data.run_id)
        except (InvalidId, TypeError):
            raise HTTPException(status_code=400, detail="Invalid run_id")
        selected_run = await db.ai_lab_runs.find_one(
            {"_id": run_oid, "user_id": user["id"], "attempt_id": attempt_id}
        )
        if not selected_run:
            raise HTTPException(status_code=404, detail="Referenced run_id not found for this attempt.")
    else:
        selected_run = all_runs[0]

    if selected_run.get("status", "completed") != "completed":
        raise HTTPException(status_code=409, detail="Referenced run is not completed.")

    clean_cards = sanitize_card_ids(mission, data.selected_card_ids)
    run_prompt = (selected_run.get("prompt_text") or "").strip()
    run_cards = list(selected_run.get("selected_card_ids") or [])
    if data.prompt_text.strip() != run_prompt or clean_cards != run_cards:
        raise HTTPException(
            status_code=409,
            detail=(
                "Submitted prompt or selected context cards do not match an executed run. "
                "Run your updated prompt/context in Step 2 before submitting."
            ),
        )

    bound_prompt = selected_run.get("prompt_text", "")
    bound_cards = run_cards
    bound_prediction = selected_run.get("predicted_failure") or ""
    bound_hash = selected_run.get("context_snapshot_hash") or assemble_context_snapshot(mission, bound_cards)["snapshot_hash"]

    evaluation = score_learner_attempt(
        mission,
        prompt_text=bound_prompt,
        selected_card_ids=bound_cards,
        critique_text=data.critique_text,
        final_note_text=data.final_note_text,
        predicted_failure=bound_prediction,
        run_count=run_count,
    )

    now = datetime.utcnow()
    upd = await db.ai_lab_attempts.update_one(
        {"_id": oid, "status": {"$ne": "submitted"}},
        {
            "$set": {
                "status": "submitted",
                "submitted_run_id": str(selected_run["_id"]),
                "context_snapshot_hash": bound_hash,
                "prompt_text": bound_prompt,
                "selected_card_ids": bound_cards,
                "predicted_failure": bound_prediction,
                "critique_text": data.critique_text,
                "final_note_text": data.final_note_text,
                "evaluation": evaluation,
                "submitted_at": now,
                "updated_at": now,
            }
        },
    )
    if upd.matched_count == 0:
        raise HTTPException(status_code=409, detail="Attempt was already submitted.")
    updated = await db.ai_lab_attempts.find_one({"_id": oid})
    return {"attempt": _serialize_attempt(updated), "evaluation": evaluation}


@router.get("/patterns")
async def list_patterns(user=Depends(get_current_user)):
    db = get_db()
    docs = await db.ai_lab_patterns.find({"user_id": user["id"]}).sort("updated_at", -1).to_list(length=50)
    return {
        "patterns": [
            {
                "pattern_id": str(d["_id"]),
                "title": d.get("title", ""),
                "template_text": d.get("template_text", ""),
                "when_not_to_use": d.get("when_not_to_use", ""),
                "required_sources_note": d.get("required_sources_note", ""),
                "mission_id": d.get("mission_id"),
                "updated_at": d["updated_at"].isoformat() if hasattr(d.get("updated_at"), "isoformat") else d.get("updated_at"),
            }
            for d in docs
        ]
    }


@router.post("/patterns")
async def save_pattern(data: SavePatternRequest, user=Depends(get_current_user)):
    db = get_db()
    now = datetime.utcnow()
    doc = {
        "user_id": user["id"],
        "title": data.title.strip(),
        "template_text": data.template_text.strip(),
        "when_not_to_use": data.when_not_to_use.strip(),
        "required_sources_note": data.required_sources_note.strip(),
        "mission_id": data.mission_id,
        "created_at": now,
        "updated_at": now,
    }
    res = await db.ai_lab_patterns.insert_one(doc)
    return {
        "pattern": {
            "pattern_id": str(res.inserted_id),
            "title": doc["title"],
            "template_text": doc["template_text"],
            "when_not_to_use": doc["when_not_to_use"],
            "required_sources_note": doc["required_sources_note"],
            "mission_id": doc["mission_id"],
            "updated_at": now.isoformat(),
        }
    }


@router.delete("/patterns/{pattern_id}")
async def delete_pattern(pattern_id: str, user=Depends(get_current_user)):
    db = get_db()
    try:
        oid = ObjectId(pattern_id)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="Invalid pattern_id")

    res = await db.ai_lab_patterns.delete_one({"_id": oid, "user_id": user["id"]})
    if res.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Pattern not found")
    return {"deleted": True, "pattern_id": pattern_id}


@router.get("/readiness-summary")
async def get_readiness_summary(user=Depends(get_current_user)):
    """Combined read-only Readiness Proof combining Human Writing Lab + AI Communication Lab G-C-V evidence."""
    db = get_db()
    user_id = user["id"]

    # Writing Lab summary (strictly isolated to placement_lab tasks & verified linked revisions)
    practice_docs = await db.practice_records.find(
        {"user_id": user_id, "track": "placement_lab"}
    ).sort("submitted_at", -1).to_list(length=500)
    practice_by_id = {str(d["_id"]): d for d in practice_docs}
    scored_practice = [
        d for d in practice_docs
        if d.get("review_status") != "unscored"
        and not d.get("fallback_used")
        and isinstance(d.get("overall_score"), (int, float))
    ]
    wl_scores = [float(d["overall_score"]) for d in scored_practice]
    wl_avg = round(sum(wl_scores) / len(wl_scores), 1) if wl_scores else None
    wl_revisions = sum(
        1
        for d in practice_docs
        if d.get("attempt_stage") == "revision"
        and d.get("parent_submission_id") in practice_by_id
        and practice_by_id[d["parent_submission_id"]].get("task_id") == d.get("task_id")
    )

    # AI Communication Lab summary
    missions = load_missions()
    attempts = await db.ai_lab_attempts.find({"user_id": user_id}).sort("updated_at", -1).to_list(length=100)
    patterns_count = await db.ai_lab_patterns.count_documents({"user_id": user_id})
    runs_count = await db.ai_lab_runs.count_documents({"user_id": user_id})

    latest_submitted_by_mission: dict[str, dict] = {}
    latest_any_by_mission: dict[str, dict] = {}
    for a in attempts:
        mid = a.get("mission_id")
        if not mid:
            continue
        if mid not in latest_any_by_mission:
            latest_any_by_mission[mid] = a
        if a.get("status") == "submitted" and mid not in latest_submitted_by_mission:
            latest_submitted_by_mission[mid] = a

    mission_rows = []
    ai_scores = []
    privacy_clean = 0
    for m in missions:
        mid = m["mission_id"]
        sub = latest_submitted_by_mission.get(mid)
        any_att = latest_any_by_mission.get(mid)
        ev = (sub.get("evaluation") or {}) if sub else {}
        cap = ev.get("learner_capability") or {}
        chk = ev.get("output_checks") or {}
        score_100 = cap.get("weighted_score_100")
        priv_flag = bool(cap.get("privacy_needs_review", False)) if sub else False
        if isinstance(score_100, (int, float)):
            ai_scores.append(float(score_100))
        if sub and not priv_flag:
            privacy_clean += 1
        mission_rows.append({
            "mission_id": mid,
            "mission_number": m.get("mission_number", 1),
            "title": m["title"],
            "gcv_focus": m.get("gcv_focus", ""),
            "status": "submitted" if sub else (any_att.get("status", "not_started") if any_att else "not_started"),
            "weighted_score_100": score_100,
            "checks_passed": chk.get("passed"),
            "checks_total": chk.get("total"),
            "privacy_needs_review": priv_flag,
            "trainer_review_status": (sub.get("instructor_review") or {}).get("review_status") if sub else None,
            "trainer_note": (sub.get("instructor_review") or {}).get("trainer_note") if sub else None,
            "submitted_at": sub["submitted_at"].isoformat() if sub and hasattr(sub.get("submitted_at"), "isoformat") else None,
        })

    ai_avg = round(sum(ai_scores) / len(ai_scores), 1) if ai_scores else None
    return {
        "learner": {
            "name": user.get("name", "Learner"),
            "email": user.get("email", ""),
            "cohort_id": user.get("cohort_id", "default-pilot"),
        },
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "writing_lab": {
            "total_submissions": len(practice_docs),
            "scored_submissions": len(scored_practice),
            "revisions_completed": wl_revisions,
            "avg_score_10": wl_avg,
        },
        "ai_communication_lab": {
            "missions_completed": len(latest_submitted_by_mission),
            "missions_total": len(missions),
            "avg_score_100": ai_avg,
            "total_runs": runs_count,
            "saved_patterns": patterns_count,
            "privacy_clean_missions": privacy_clean,
            "missions": mission_rows,
        },
    }
