"""
routes/practice.py — Practice Mode & Placement Writing Lab Routes

Key industry-grade guarantees:
- Zero blocking debug HTTP calls on the FastAPI event loop
- In-memory cached template catalog (with Placement Writing Lab always unlocked for pilot cohorts)
- Strict task-mode enforcement:
    * unaided (Baseline A / Unseen Transfer B): rejects live AI hints with 403
    * hints_only (Placement Lab practice): strips direct auto-rewrites; returns guiding hints only
- Scoring integrity: NEVER saves a fallback 5.0/10 score on evaluation failure!
  Marks failed evaluations `review_status = "unscored"`, `overall_score = None`, records
  `rubric_version`, `model_name`, `provider`, and excludes them from averages & stats.
- Linked Draft -> Feedback -> Revision chain via `parent_submission_id` & `attempt_stage`.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from config import (
    get_db,
    PILOT_MAX_REVIEWS_PER_LEARNER,
    PILOT_MAX_PROVIDER_CALLS_PER_LEARNER,
    PILOT_MAX_PROVIDER_CALLS_PER_COHORT,
)
from middleware.auth_middleware import get_current_user
from models.schemas import SubmitPracticeRequest
from services import analytics_service
from services.checker_service import check_text
from services.pattern_service import (
    add_credits,
    calculate_practice_credits,
    check_practice_badges,
    save_errors,
    update_streak,
)
from services.placement_evaluator import (
    RUBRIC_VERSION,
    evaluate_placement_submission,
    run_local_grammar_offthread,
    strip_corrections_for_hints_only,
)

logger = logging.getLogger("writewisely.practice")
router = APIRouter()

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
_TEMPLATES_CACHE: Optional[list] = None
_TEMPLATES_MTIME: float = 0.0


def _level_name(level_num: int) -> str:
    if level_num <= 10:
        return "beginner"
    if level_num <= 20:
        return "intermediate"
    return "advanced"


def _get_templates() -> list:
    """Load practice templates with mtime-aware in-memory cache."""
    global _TEMPLATES_CACHE, _TEMPLATES_MTIME
    path = DATA_DIR / "practice_templates.json"
    try:
        mtime = path.stat().st_mtime
        if _TEMPLATES_CACHE is None or mtime != _TEMPLATES_MTIME:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            _TEMPLATES_CACHE = data.get("templates", [])
            _TEMPLATES_MTIME = mtime
        return _TEMPLATES_CACHE
    except FileNotFoundError:
        return []




async def _is_transfer_task_released(db, cohort_id: str, task_id: str) -> bool:
    """Return True iff the cohort instructor has released this unseen transfer brief (and any window is still active)."""
    if not cohort_id:
        return False
    settings = await db.cohort_settings.find_one({"cohort_id": cohort_id})
    if not settings:
        return False
    expires_at = settings.get("expires_at")
    if isinstance(expires_at, datetime) and expires_at <= datetime.utcnow():
        return False
    if settings.get("release_all_transfers") is True:
        return True
    released = settings.get("released_transfer_tasks") or []
    return task_id in released


def _is_scored_record(rec: dict) -> bool:
    if rec.get("review_status") == "unscored":
        return False
    if rec.get("overall_score") is None:
        return False
    if rec.get("fallback_used") is True and rec.get("review_status") != "instructor_verified":
        return False
    return True


def _serialize_instructor_override(rec: dict) -> Optional[dict]:
    ov = rec.get("instructor_override")
    if not isinstance(ov, dict):
        ov = {}
    comment = (ov.get("comment") or "").strip() or None
    override_reason = (rec.get("override_reason") or "").strip() or None
    overridden_by = ov.get("overridden_by") or rec.get("overridden_by")
    overridden_at = ov.get("overridden_at")
    overridden_overall_score = ov.get("overall_score")
    if not any(v is not None for v in (comment, override_reason, overridden_by, overridden_at, overridden_overall_score)):
        return None
    return {
        "comment": comment,
        "override_reason": override_reason,
        "overridden_by": overridden_by,
        "overridden_at": overridden_at.isoformat() if hasattr(overridden_at, "isoformat") else overridden_at,
        "overridden_overall_score": float(overridden_overall_score) if overridden_overall_score is not None else None,
    }


def _sanitize_originality_telemetry(raw) -> Optional[dict]:
    if raw is None:
        return None
    data = raw.model_dump() if hasattr(raw, "model_dump") else dict(raw)
    paste_count = max(0, min(int(data.get("paste_count", 0) or 0), 5000))
    large_paste_count = max(0, min(int(data.get("large_paste_count", 0) or 0), paste_count))
    pasted_chars = max(0, min(int(data.get("pasted_chars", 0) or 0), 100000))
    typed_chars = max(0, min(int(data.get("typed_chars", 0) or 0), 100000))
    total_chars = typed_chars + pasted_chars
    typed_ratio_pct = round((typed_chars / total_chars) * 100.0, 1) if total_chars > 0 else 100.0
    active_typing_seconds = max(0, min(int(data.get("active_typing_seconds", 0) or 0), 86400))
    tab_blur_count = max(0, min(int(data.get("tab_blur_count", 0) or 0), 5000))
    return {
        "paste_count": paste_count,
        "large_paste_count": large_paste_count,
        "pasted_chars": pasted_chars,
        "typed_chars": typed_chars,
        "typed_ratio_pct": typed_ratio_pct,
        "active_typing_seconds": active_typing_seconds,
        "tab_blur_count": tab_blur_count,
        "flagged": typed_ratio_pct < 70.0 or large_paste_count >= 1,
    }


def _type_icon(task_type: str) -> str:
    icons = {
        "email": "email",
        "professional_email": "email",
        "letter": "document",
        "report": "report",
        "status_update": "status",
        "handover": "handover",
        "escalation": "escalation",
        "meeting_followup": "meeting",
        "clarification": "clarification",
        "conversation": "chat",
        "article": "article",
        "essay": "essay",
    }
    return icons.get(task_type, "document")


# ─── GET /api/practice/templates ──────────────────────────────
@router.get("/templates")
async def get_templates(
    track: Optional[str] = Query(default=None, description="Filter by track: 'placement_lab' or 'all'"),
    user=Depends(get_current_user),
):
    """Return task templates (Placement Writing Lab tasks are always unlocked for cohort learners)."""
    db = get_db()
    user_level_num = user.get("profile", {}).get("current_level", 1)
    level_cat = _level_name(user_level_num)
    level_order = {"beginner": 0, "intermediate": 1, "advanced": 2}
    user_level_order = level_order.get(level_cat, 0)

    templates = _get_templates()
    if track == "placement_lab":
        templates = [t for t in templates if t.get("track") == "placement_lab"]

    # Batch-fetch user's practice records in a single query (eliminates N+1 queries)
    all_records = await db.practice_records.find(
        {"user_id": user["id"]}
    ).sort("submitted_at", -1).to_list(length=500)

    records_by_task: dict[str, list] = {}
    for rec in all_records:
        tid = rec.get("task_id")
        if tid:
            records_by_task.setdefault(tid, []).append(rec)

    app_role = (user.get("app_role") or "learner").lower()
    is_staff = app_role in {"instructor", "admin"}
    cohort_id = user.get("cohort_id", "default-pilot")

    enriched = []
    for t in templates:
        is_pl = t.get("track") == "placement_lab"
        t_level = t.get("level", "beginner")
        t_level_order = level_order.get(t_level, 0)

        if not is_pl and t_level_order > user_level_order + 1:
            continue

        item = dict(t)
        is_transfer = is_pl and item.get("pair_role") == "transfer_b"
        if is_transfer and not is_staff:
            released = await _is_transfer_task_released(db, cohort_id, item["task_id"])
            locked = not released
        else:
            locked = False if is_pl else (t_level_order > user_level_order)

        if locked and is_transfer:
            item["lock_reason"] = "Locked until your instructor releases this unseen transfer brief."
            item["prompt"] = ""
            item["description"] = "Locked unseen transfer assessment — your instructor will release this brief after practice."
        elif not item.get("description"):
            prompt_first = item.get("prompt", "").split("\n")[0]
            item["description"] = prompt_first[:130] + ("..." if len(prompt_first) > 130 else "")

        recs = records_by_task.get(item["task_id"], [])
        scored_recs = [r for r in recs if _is_scored_record(r)]
        unscored_recs = [r for r in recs if not _is_scored_record(r)]
        has_revision = any(
            r.get("attempt_stage") == "revision" or r.get("parent_submission_id") or r.get("attempt_number", 1) >= 2
            for r in recs
        )

        if not recs:
            lab_status = "not_started"
        elif unscored_recs and not scored_recs:
            lab_status = "unscored_pending"
        elif has_revision:
            lab_status = "revision_completed"
        else:
            lab_status = "draft_submitted"

        enriched.append({
            **item,
            "locked": locked,
            "times_done": len(recs),
            "last_score": scored_recs[0].get("overall_score") if scored_recs else None,
            "last_review_status": recs[0].get("review_status", "scored") if recs else None,
            "lab_status": lab_status,
            "has_revision": has_revision,
            "icon": _type_icon(item.get("type", "")),
        })

    # Placement Lab tasks first, then unlocked legacy tasks, then locked legacy tasks
    enriched.sort(key=lambda x: (0 if x.get("track") == "placement_lab" else 1, x["locked"], x.get("difficulty", 1)))
    return {"templates": enriched, "user_level": level_cat}


# ─── GET /api/practice/templates/:taskId ──────────────────────
@router.get("/templates/{task_id}")
async def get_template(task_id: str, user=Depends(get_current_user)):
    """Get single template details with linked draft/revision history."""
    db = get_db()
    templates = _get_templates()
    task = next((t for t in templates if t["task_id"] == task_id), None)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    if task.get("track") == "placement_lab" and task.get("pair_role") == "transfer_b":
        app_role = (user.get("app_role") or "learner").lower()
        if app_role not in {"instructor", "admin"}:
            cohort_id = user.get("cohort_id", "default-pilot")
            if not await _is_transfer_task_released(db, cohort_id, task_id):
                raise HTTPException(
                    status_code=403,
                    detail="This unseen transfer assessment is locked until your instructor releases it.",
                )

    records = await db.practice_records.find(
        {"user_id": user["id"], "task_id": task_id}
    ).sort("submitted_at", -1).to_list(length=15)

    scored_recs = [r for r in records if _is_scored_record(r)]

    return {
        **task,
        "icon": _type_icon(task.get("type", "")),
        "times_done": len(records),
        "last_score": scored_recs[0].get("overall_score") if scored_recs else None,
        "history": [
            {
                "practice_id": str(r["_id"]),
                "overall_score": r.get("overall_score") if _is_scored_record(r) else None,
                "review_status": r.get("review_status", "scored" if _is_scored_record(r) else "unscored"),
                "rubric_version": r.get("rubric_version", RUBRIC_VERSION),
                "rubric_scores": r.get("rubric_scores") or r.get("analysis", {}).get("category_scores", {}),
                "attempt_stage": r.get("attempt_stage", "draft"),
                "attempt_number": r.get("attempt_number", 1),
                "parent_submission_id": r.get("parent_submission_id"),
                "submitted_text": r.get("submitted_text", ""),
                "credits_earned": r.get("credits_earned", 0),
                "submitted_at": r.get("submitted_at"),
                "mode": r.get("task_mode") or r.get("mode"),
                "instructor_override": _serialize_instructor_override(r),
                "originality_telemetry": r.get("originality_telemetry"),
            }
            for r in records[:10]
        ],
    }


# ─── POST /api/practice/check (live mode) ─────────────────────
class CheckLiveRequest(BaseModel):
    text: str = Field(..., max_length=12000)
    task_type: str = "general"
    task_id: Optional[str] = None
    hints_only: bool = True


@router.post("/check")
async def check_live(data: CheckLiveRequest, user=Depends(get_current_user)):
    """
    Live mode check:
    - Rejects with 403 if the task is an `unaided` assessment (Baseline A / Transfer B).
    - In Hints-Only mode, strictly strips direct correction/suggestion rewrites.
    """
    if data.task_id:
        task = next((t for t in _get_templates() if t["task_id"] == data.task_id), None)
        if task and task.get("task_mode") == "unaided":
            raise HTTPException(
                status_code=403,
                detail="Live AI hints are disabled for unaided baseline and transfer assessments.",
            )

    trimmed = data.text.strip()
    if not trimmed or not any(ch.isalpha() for ch in trimmed):
        return {"errors": [], "error_count": {"spelling": 0, "grammar": 0}}

    user_level_num = user.get("profile", {}).get("current_level", 1)
    level_cat = _level_name(user_level_num)

    try:
        result = await check_text(
            text=data.text,
            mode="practice_live",
            context=data.task_type,
            user_level=level_cat,
            user_id=user["id"],
        )
    except Exception as exc:
        logger.warning("Live check failed (%s)", type(exc).__name__)
        return {"errors": [], "error_count": {"spelling": 0, "grammar": 0}}

    errors = result.get("errors", [])

    if data.hints_only:
        cleaned_errors = strip_corrections_for_hints_only(errors)
    else:
        cleaned_errors = []
        for err in errors:
            raw_type = str(err.get("type", "grammar")).strip().lower().replace(" ", "_")
            is_spelling = raw_type == "spelling" or str(err.get("color", "")).lower() == "red"
            err_type = "spelling" if is_spelling else "grammar"
            cleaned_errors.append({
                "type": err_type,
                "word": (err.get("word") or err.get("original") or "").strip(),
                "hint": err.get("hint", "Check this phrase"),
                "position": err.get("position", {}),
                "severity": err.get("severity", "minor"),
                "color": "red" if is_spelling else "yellow",
            })

    error_count = {
        "spelling": sum(1 for e in cleaned_errors if e["type"] == "spelling"),
        "grammar": sum(1 for e in cleaned_errors if e["type"] != "spelling"),
    }
    return {"errors": cleaned_errors, "error_count": error_count, "hints_only": True}


# ─── POST /api/practice/submit ───────────────────────────────
@router.post("/submit")
async def submit_practice(data: SubmitPracticeRequest, user=Depends(get_current_user)):
    """
    Submit a writing draft or revision.
    - Placement Writing Lab tasks use the 5-dimension rubric evaluator (evidence quotes + version).
    - NEVER fabricates a fallback 5.0/10 score on failure; marks attempt `review_status = "unscored"`
      with `overall_score = None` and excludes it from averages/stats until instructor review.
    """
    db = get_db()
    user_id = user["id"]
    cohort_id = user.get("cohort_id", "default-pilot")
    user_level_num = user.get("profile", {}).get("current_level", 1)
    level_name = _level_name(user_level_num)

    templates = {t["task_id"]: t for t in _get_templates()}
    task = templates.get(data.task_id, {})

    task_prompt = task.get("prompt", "Free writing practice")
    task_type = task.get("type", "general")
    task_credits = task.get("credits", 30)
    context_type = task.get("context", task_type)
    is_placement_lab = task.get("track") == "placement_lab"
    effective_mode = task.get("task_mode") or data.mode

    stripped_text = data.text.strip()
    word_count = len(stripped_text.split()) if stripped_text else 0
    if word_count == 0:
        raise HTTPException(status_code=400, detail="Please write something before submitting.")

    # ── Enforce trainer-release gate for unseen transfer assessments ──
    app_role = (user.get("app_role") or "learner").lower()
    if is_placement_lab and task.get("pair_role") == "transfer_b" and app_role not in {"instructor", "admin"}:
        if not await _is_transfer_task_released(db, cohort_id, data.task_id):
            raise HTTPException(
                status_code=403,
                detail="This unseen transfer assessment is locked until your instructor releases it.",
            )

    # Validate parent_submission_id ownership & same-task linkage if submitting a linked revision
    parent_submission_id = None
    root_submission_id = None
    attempt_stage = data.attempt_stage
    if data.parent_submission_id:
        try:
            parent_oid = ObjectId(data.parent_submission_id)
        except (InvalidId, TypeError):
            raise HTTPException(status_code=400, detail="Invalid parent_submission_id.")
        parent_doc = await db.practice_records.find_one({"_id": parent_oid, "user_id": user_id})
        if not parent_doc:
            raise HTTPException(status_code=404, detail="Referenced draft submission not found.")
        if parent_doc.get("task_id") and parent_doc.get("task_id") != data.task_id:
            raise HTTPException(status_code=400, detail="Revision must reference a draft for the same task.")
        parent_submission_id = str(parent_doc["_id"])
        root_submission_id = parent_doc.get("root_submission_id") or parent_submission_id
        attempt_stage = "revision"

    # ── Enforce hard LLM provider invocation budget ceilings (independent of accepted scores) ──
    if PILOT_MAX_PROVIDER_CALLS_PER_LEARNER > 0:
        learner_calls = await db.provider_invocations.count_documents({"user_id": user_id})
        if learner_calls >= PILOT_MAX_PROVIDER_CALLS_PER_LEARNER:
            raise HTTPException(
                status_code=429,
                detail=(
                    f"Pilot AI evaluation call budget reached ({PILOT_MAX_PROVIDER_CALLS_PER_LEARNER} calls). "
                    "Please contact your instructor to continue."
                ),
            )
    if PILOT_MAX_PROVIDER_CALLS_PER_COHORT > 0 and cohort_id:
        cohort_calls = await db.provider_invocations.count_documents({"cohort_id": cohort_id})
        if cohort_calls >= PILOT_MAX_PROVIDER_CALLS_PER_COHORT:
            raise HTTPException(
                status_code=429,
                detail=(
                    f"Cohort AI evaluation call ceiling reached ({PILOT_MAX_PROVIDER_CALLS_PER_COHORT} calls). "
                    "Please ask your instructor to review remaining drafts manually."
                ),
            )

    # ── Enforce per-learner pilot scored review cap ──
    if PILOT_MAX_REVIEWS_PER_LEARNER > 0:
        scored_review_count = await db.practice_records.count_documents({
            "user_id": user_id,
            "review_status": {"$in": ["scored", "instructor_verified"]},
            "overall_score": {"$ne": None},
        })
        if scored_review_count >= PILOT_MAX_REVIEWS_PER_LEARNER:
            raise HTTPException(
                status_code=429,
                detail=(
                    f"Pilot review quota reached ({PILOT_MAX_REVIEWS_PER_LEARNER} scored reviews). "
                    "Please contact your instructor to continue or review your existing feedback."
                ),
            )

    # Reserve provider invocation slot BEFORE calling the LLM so failed/unscored attempts still count against spend ceiling
    invocation_res = await db.provider_invocations.insert_one({
        "user_id": user_id,
        "cohort_id": cohort_id,
        "task_id": data.task_id,
        "status": "reserved",
        "created_at": datetime.utcnow(),
    })
    invocation_id = invocation_res.inserted_id

    # ── Evaluate submission (NO silent fake 5.0 fallback!) ──
    if is_placement_lab:
        local_errs = (
            []
            if effective_mode == "unaided"
            else strip_corrections_for_hints_only(
                await run_local_grammar_offthread(data.text, hints_only=True)
            )
        )
        analysis = await evaluate_placement_submission(
            task, data.text, task_mode=effective_mode, local_errors=local_errs
        )
    else:
        try:
            raw_analysis = await check_text(
                text=data.text,
                mode="practice_analysis",
                context=context_type,
                user_level=level_name,
                user_id=user_id,
                task_prompt=task_prompt,
            )
            raw_score = raw_analysis.get("overall_score")
            if raw_analysis.get("fallback_used") or raw_analysis.get("evaluation_failed") or raw_score is None:
                analysis = {
                    **raw_analysis,
                    "review_status": "unscored",
                    "overall_score": None,
                    "rubric_version": "legacy_v2.0",
                    "model_name": raw_analysis.get("engine"),
                    "provider": raw_analysis.get("engine"),
                    "fallback_used": True,
                    "evaluation_error": raw_analysis.get("error_code") or "evaluation_failed",
                }
            else:
                analysis = {
                    **raw_analysis,
                    "review_status": "scored",
                    "overall_score": round(float(raw_score), 1),
                    "rubric_version": "legacy_v2.0",
                    "model_name": raw_analysis.get("engine", "local"),
                    "provider": raw_analysis.get("engine", "local"),
                    "fallback_used": False,
                }
        except Exception as exc:
            logger.warning("Practice evaluation failed (%s); saving as unscored.", type(exc).__name__)
            analysis = {
                "review_status": "unscored",
                "overall_score": None,
                "category_scores": {},
                "errors": [],
                "improved_version": "",
                "strengths": [],
                "areas_to_improve": [],
                "confidence_note": "Automated evaluation failed. Attempt saved as unscored for review.",
                "rubric_version": "legacy_v2.0",
                "model_name": None,
                "provider": None,
                "fallback_used": True,
                "evaluation_error": f"exception:{type(exc).__name__}",
            }

    review_status = analysis.get("review_status", "unscored")
    try:
        await db.provider_invocations.update_one(
            {"_id": invocation_id},
            {"$set": {
                "status": review_status,
                "provider": analysis.get("provider"),
                "model_name": analysis.get("model_name"),
                "token_usage": analysis.get("token_usage"),
                "evaluation_error": analysis.get("evaluation_error"),
                "completed_at": datetime.utcnow(),
            }},
        )
    except Exception:
        pass
    score = analysis.get("overall_score")  # float or None
    total_errors = len(analysis.get("errors", []))
    is_scored = review_status == "scored" and score is not None

    # Award credits only for genuinely scored attempts
    credits = 0
    if is_scored:
        existing_type_count = await db.practice_records.count_documents({
            "user_id": user_id,
            "task_type": task_type,
        })
        credits_breakdown = calculate_practice_credits(
            base_credits=task_credits,
            score=float(score),
            is_first_time_type=(existing_type_count == 0),
            total_errors=total_errors,
        )
        credits = credits_breakdown["total"]

    originality_telemetry = _sanitize_originality_telemetry(data.originality_telemetry)
    record = {
        "user_id": user_id,
        "cohort_id": cohort_id,
        "task_id": data.task_id,
        "task_type": task_type,
        "track": task.get("track", "legacy"),
        "pair_role": task.get("pair_role"),
        "task_mode": effective_mode,
        "task_prompt": task_prompt,
        "submitted_text": data.text,
        "word_count": word_count,
        "mode": data.mode,
        "attempt_number": data.attempt_number,
        "attempt_stage": attempt_stage,
        "parent_submission_id": parent_submission_id,
        "root_submission_id": root_submission_id,
        "submitted_at": datetime.utcnow(),
        "review_status": review_status,
        "overall_score": float(score) if is_scored else None,
        "rubric_scores": analysis.get("rubric_scores") or (analysis.get("category_scores") if is_scored else None),
        "rubric_version": analysis.get("rubric_version", RUBRIC_VERSION),
        "model_name": analysis.get("model_name"),
        "provider": analysis.get("provider"),
        "evidence_quotes": analysis.get("evidence_quotes", {}),
        "confidence_note": analysis.get("confidence_note"),
        "token_usage": analysis.get("token_usage"),
        "evaluation_error": analysis.get("evaluation_error"),
        "analysis": analysis,
        "errors_found": total_errors,
        "credits_earned": credits,
        "fallback_used": not is_scored,
        "originality_telemetry": originality_telemetry,
    }

    insert_result = await db.practice_records.insert_one(record)
    practice_id = str(insert_result.inserted_id)

    new_credit_total = 0
    if credits > 0:
        new_credit_total = await add_credits(user_id, credits, f"Practice: {task_type} (score {score})")

    await update_streak(user_id)
    await db.users.update_one(
        {"_id": ObjectId(user_id)},
        {"$inc": {"profile.total_words_written": word_count}},
    )

    if analysis.get("errors"):
        try:
            await save_errors(user_id, analysis["errors"], "practice")
        except Exception:
            pass

    try:
        newly_earned_badges = await check_practice_badges(user_id, db)
    except Exception:
        newly_earned_badges = []

    updated_user = await db.users.find_one({"_id": ObjectId(user_id)})
    current_streak = updated_user.get("profile", {}).get("current_streak", 0) if updated_user else 0

    # Update analytics ONLY with genuinely scored attempts (unscored never pollutes averages)
    if is_scored:
        try:
            error_counts = analytics_service.count_errors_by_type(analysis.get("errors", []))
            week_start = (date.today() - timedelta(days=date.today().weekday())).isoformat()
            active_secs = (originality_telemetry or {}).get("active_typing_seconds", 0)
            dur_minutes = round(active_secs / 60.0, 2) if active_secs and active_secs > 0 else 0
            await analytics_service.update_daily_stats_after_activity(
                user_id=user_id,
                activity_type="practice",
                data={
                    "score": float(score),
                    "words": word_count,
                    "credits": credits,
                    "task_type": task_type,
                    "total_errors": total_errors,
                    "error_counts": error_counts,
                    "duration_minutes": dur_minutes,
                },
                db=db,
            )
            await analytics_service.aggregate_weekly_stats(user_id, week_start, db)
            today = date.today()
            await analytics_service.aggregate_monthly_stats(user_id, today.month, today.year, db)
        except Exception as exc:
            logger.warning("Analytics update failed (%s)", type(exc).__name__)

    return {
        "practice_id": practice_id,
        "review_status": review_status,
        "overall_score": float(score) if is_scored else None,
        "rubric_version": analysis.get("rubric_version", RUBRIC_VERSION),
        "model_name": analysis.get("model_name"),
        "provider": analysis.get("provider"),
        "task_mode": effective_mode,
        "attempt_stage": attempt_stage,
        "parent_submission_id": parent_submission_id,
        "category_scores": analysis.get("category_scores", {}),
        "rubric_scores": analysis.get("rubric_scores"),
        "criterion_feedback": analysis.get("criterion_feedback", {}),
        "evidence_quotes": analysis.get("evidence_quotes", {}),
        "confidence_note": analysis.get("confidence_note"),
        "errors": analysis.get("errors", []),
        "improved_version": analysis.get("improved_version", ""),
        "strengths": analysis.get("strengths", []),
        "areas_to_improve": analysis.get("areas_to_improve", []),
        "credits_earned": credits,
        "new_credit_total": new_credit_total,
        "current_streak": current_streak,
        "newly_earned_badges": newly_earned_badges,
        "fallback_used": not is_scored,
        "evaluation_error": analysis.get("evaluation_error"),
        "originality_telemetry": originality_telemetry,
    }


# ─── GET /api/practice/history ────────────────────────────────
@router.get("/history")
async def get_history(user=Depends(get_current_user)):
    """Get user's practice history (excludes unscored attempts from average score)."""
    db = get_db()
    user_id = user["id"]

    records = await db.practice_records.find(
        {"user_id": user_id}
    ).sort("submitted_at", -1).to_list(length=50)

    templates_map = {t["task_id"]: t.get("title", t["task_id"]) for t in _get_templates()}

    history = []
    scored_values = []
    unscored_count = 0
    for r in records:
        scored = _is_scored_record(r)
        if scored:
            scored_values.append(float(r["overall_score"]))
        else:
            unscored_count += 1
        history.append({
            "practice_id": str(r["_id"]),
            "task_id": r.get("task_id"),
            "task_title": templates_map.get(r.get("task_id"), r.get("task_type", "Practice")),
            "task_type": r.get("task_type"),
            "task_mode": r.get("task_mode") or r.get("mode"),
            "attempt_stage": r.get("attempt_stage", "draft"),
            "attempt_number": r.get("attempt_number", 1),
            "parent_submission_id": r.get("parent_submission_id"),
            "word_count": r.get("word_count", 0),
            "review_status": r.get("review_status", "scored" if scored else "unscored"),
            "overall_score": float(r["overall_score"]) if scored else None,
            "rubric_version": r.get("rubric_version", RUBRIC_VERSION),
            "errors_found": r.get("errors_found", 0),
            "credits_earned": r.get("credits_earned", 0),
            "submitted_at": r.get("submitted_at"),
            "instructor_override": _serialize_instructor_override(r),
        })

    avg_score = round(sum(scored_values) / len(scored_values), 2) if scored_values else None

    return {
        "history": history,
        "total_completed": len(records),
        "scored_count": len(scored_values),
        "unscored_count": unscored_count,
        "avg_score": avg_score,
    }
