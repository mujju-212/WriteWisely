"""
routes/learning.py — Learning Mode Routes
Levels, Lessons, Quizzes, Assignments
"""

from fastapi import APIRouter, HTTPException, Depends
from bson import ObjectId
from datetime import datetime
import json
from pathlib import Path

from config import get_db
from middleware.auth_middleware import get_current_user
from services.pattern_service import add_credits, save_errors, create_notification, CREDIT_VALUES
from services.checker_service import check_text
from services import analytics_service
from models.schemas import SubmitQuizRequest, SubmitAssignmentRequest

router = APIRouter()

BASE_DIR = Path(__file__).resolve().parents[1]
LESSONS_DIR = BASE_DIR / "data" / "lessons"
QUIZZES_DIR = BASE_DIR / "data" / "quizzes"


async def _ensure_level_unlocked(db, user: dict, level_id: int) -> dict | None:
    """Enforce strict sequential level lock: allow levels <= current_level or already started."""
    user_id = user["id"]
    current_level = user.get("profile", {}).get("current_level", 1)
    existing = await db.learning_progress.find_one(
        {"user_id": user_id, "level_number": level_id}
    )
    if existing:
        return existing
    if level_id > current_level:
        raise HTTPException(
            status_code=403,
            detail=f"Level {level_id} is locked. Complete earlier levels first.",
        )
    return None


RUBRIC_DRILL_MAP = {
    "clarity": [(13, "Active voice & direct phrasing"), (12, "Modifiers & sentence clarity"), (22, "Conciseness & plain English"), (24, "Parallel structure")],
    "accuracy": [(26, "Evidence calibration & analytical precision"), (14, "Commonly confused words"), (3, "Core grammar accuracy")],
    "tone": [(21, "Diplomatic workplace tone"), (19, "Professional global English"), (5, "Formal vs informal register")],
    "purpose": [(18, "Prepositions & clear intent"), (27, "Executive & business structure")],
    "next_action": [(19, "Clear requests & workplace English"), (27, "Actionable business closing")],
}

ERROR_PATTERN_DRILL_MAP = {
    "spelling": 1,
    "punctuation": 2,
    "grammar": 3,
    "sentence_structure": 4,
    "capitalization": 6,
    "apostrophe": 7,
    "article": 8,
    "tense": 9,
    "homophone": 10,
    "word_choice": 14,
    "passive": 13,
    "modifier": 12,
    "parallel": 24,
    "conciseness": 22,
}


def _load_lesson_title(level_id: int) -> str:
    path = LESSONS_DIR / f"level_{level_id:02d}.json"
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f).get("title", f"Level {level_id}")
        except Exception:
            pass
    return f"Level {level_id}"


def _is_scored_practice(rec: dict) -> bool:
    if rec.get("review_status") == "unscored":
        return False
    if not isinstance(rec.get("overall_score"), (int, float)):
        return False
    if rec.get("fallback_used") is True and rec.get("review_status") != "instructor_verified":
        return False
    return True


# ─── Get All Levels ───────────────────────────────────────────
@router.get("/levels")
async def get_all_levels(user=Depends(get_current_user)):
    db = get_db()
    user_id = user["id"]
    user_level = user.get("profile", {}).get("current_level", 1)
    
    # Load all lesson files
    levels = []
    for i in range(1, 31):
        filename = LESSONS_DIR / f"level_{i:02d}.json"
        has_content = filename.exists()
        
        level_data = {"level_id": i, "title": f"Level {i}", "topic": "", "category": "beginner"}
        level_data["has_content"] = has_content
        
        if has_content:
            try:
                with open(filename, "r", encoding="utf-8") as f:
                    data = json.load(f)
                level_data["title"] = data.get("title", f"Level {i}")
                level_data["topic"] = data.get("topic", "")
                level_data["category"] = data.get("category", "beginner")
            except Exception:
                pass
        
        # Get user's progress for this level
        progress = await db.learning_progress.find_one(
            {"user_id": user_id, "level_number": i}
        )
        
        if not has_content:
            level_data["status"] = "coming_soon"
        elif progress:
            level_data["status"] = progress.get("status", "available")
            level_data["score"] = progress.get("assignment", {}).get("score")
            quiz_scores = progress.get("quiz_scores") or []
            if quiz_scores:
                last_q = quiz_scores[-1]
                level_data["quiz_score"] = last_q.get("score")
                level_data["quiz_total"] = last_q.get("total", 10)
            level_data["credits_earned"] = progress.get("credits_earned", 0)
        elif i <= user_level:
            level_data["status"] = "available"
        else:
            level_data["status"] = "locked"
        
        # Categorize
        if i <= 10:
            level_data["category"] = "beginner"
        elif i <= 20:
            level_data["category"] = "intermediate"
        else:
            level_data["category"] = "advanced"
        
        levels.append(level_data)
    
    return {"levels": levels}


@router.get("/recommended-drills")
async def get_recommended_drills(limit: int = 5, user=Depends(get_current_user)):
    """Return 3-5 personalized micro-drills from rubric weaknesses, error patterns, and next level."""
    db = get_db()
    user_id = user["id"]
    current_level = int(user.get("profile", {}).get("current_level", 1))
    cap = max(3, min(limit, 5))

    progress_docs = await db.learning_progress.find({"user_id": user_id}).to_list(length=30)
    started_levels = {p.get("level_number") for p in progress_docs if p.get("level_number")}
    completed_levels = {p.get("level_number") for p in progress_docs if p.get("status") == "completed"}

    practice_docs = await db.practice_records.find(
        {"user_id": user_id}
    ).sort("submitted_at", -1).to_list(length=10)
    scored = [p for p in practice_docs if _is_scored_practice(p)]

    drills: list[dict] = []
    seen_levels: set[int] = set()

    def _add(level_id: int, source: str, reason: str, priority: str):
        if level_id in seen_levels or not (1 <= level_id <= 30):
            return
        if not (LESSONS_DIR / f"level_{level_id:02d}.json").exists():
            return
        seen_levels.add(level_id)
        drills.append({
            "level_id": level_id,
            "title": _load_lesson_title(level_id),
            "source": source,
            "reason": reason,
            "priority": priority,
            "unlocked": level_id <= current_level or level_id in started_levels,
            "completed": level_id in completed_levels,
        })

    if scored:
        latest = scored[0]
        rubric = (
            (latest.get("instructor_override") or {}).get("rubric_scores")
            or latest.get("rubric_scores")
            or {}
        )
        weak_dims = sorted(
            [(dim, float(val)) for dim, val in rubric.items() if dim in RUBRIC_DRILL_MAP and isinstance(val, (int, float))],
            key=lambda x: x[1],
        )
        for dim, score in weak_dims[:3]:
            if score >= 8.0:
                continue
            priority = "high" if score < 6.0 else "medium"
            for level_id, focus in RUBRIC_DRILL_MAP[dim]:
                if level_id not in seen_levels:
                    _add(
                        level_id,
                        "rubric_weakness",
                        f"Recent {dim.replace('_', ' ')} score was {score:.1f}/10 — practice {focus}.",
                        priority,
                    )
                    break

    top_errors = await db.error_patterns.find(
        {"user_id": user_id}
    ).sort("frequency", -1).limit(5).to_list(length=5)
    for err in top_errors:
        if len(drills) >= cap:
            break
        raw_type = str(err.get("error_type", "")).lower().replace("-", "_").replace(" ", "_")
        freq = int(err.get("frequency", 1))
        matched_level = ERROR_PATTERN_DRILL_MAP.get(raw_type)
        if matched_level is None:
            for key, lid in ERROR_PATTERN_DRILL_MAP.items():
                if key in raw_type:
                    matched_level = lid
                    break
        if matched_level:
            priority = "high" if freq >= 5 else "medium"
            _add(
                matched_level,
                "error_pattern",
                f"Recurring {raw_type.replace('_', ' ')} pattern ({freq}x in your writing).",
                priority,
            )

    for candidate in [current_level, *range(1, 31)]:
        if len(drills) >= 3 and candidate != current_level:
            break
        if len(drills) >= cap:
            break
        if candidate not in completed_levels:
            reason_text = (
                f"Current milestone — Level {candidate} in your learning path."
                if candidate == current_level
                else f"Upcoming Level {candidate} drill building on Level {current_level}."
            )
            _add(
                candidate,
                "next_level",
                reason_text,
                "low",
            )

    priority_rank = {"high": 0, "medium": 1, "low": 2}
    drills.sort(key=lambda d: (priority_rank.get(d["priority"], 3), d["level_id"]))

    return {
        "current_level": current_level,
        "count": len(drills[:cap]),
        "drills": drills[:cap],
    }


# ─── Get Single Lesson ────────────────────────────────────────
@router.get("/levels/{level_id}")
async def get_lesson(level_id: int, user=Depends(get_current_user)):
    filename = LESSONS_DIR / f"level_{level_id:02d}.json"
    
    if not filename.exists():
        raise HTTPException(status_code=404, detail=f"Lesson {level_id} is coming soon")
    
    db = get_db()
    progress = await _ensure_level_unlocked(db, user, level_id) or {}

    with open(filename, "r", encoding="utf-8") as f:
        lesson = json.load(f)

    # Load quiz questions (strip answer keys & explanations before submission!)
    quiz_questions = []
    quiz_file = QUIZZES_DIR / f"quiz_{level_id:02d}.json"
    if quiz_file.exists():
        with open(quiz_file, "r", encoding="utf-8") as f:
            quiz_data = json.load(f)
        quiz_questions = quiz_data.get("questions", [])
    elif "quiz" in lesson:
        quiz_questions = lesson.get("quiz", {}).get("questions", [])

    sanitized_questions = [
        {k: v for k, v in q.items() if k not in {"correct", "explanation"}}
        for q in quiz_questions
    ]

    return {
        "lesson": lesson,
        "quiz": {"questions": sanitized_questions},
        "progress": {
            "lesson_read": progress.get("lesson_read", False),
            "quiz_completed": bool(progress.get("quiz_scores")),
            "quiz_score": progress.get("quiz_scores", [{}])[-1].get("score", 0) if progress.get("quiz_scores") else 0,
            "quiz_total": progress.get("quiz_scores", [{}])[-1].get("total", 0) if progress.get("quiz_scores") else 0,
            "assignment_submitted": progress.get("assignment", {}).get("submitted", False),
            "assignment_score": progress.get("assignment", {}).get("score", 0),
            "assignment_total": progress.get("assignment", {}).get("total", 0),
            "assignment_review": progress.get("assignment", {}).get("review", []),
            "credits_earned": progress.get("credits_earned", 0),
            "status": progress.get("status", "available"),
        }
    }


# ─── Mark Lesson Read ─────────────────────────────────────────
@router.post("/lesson/{level_id}/complete")
async def mark_lesson_read(level_id: int, user=Depends(get_current_user)):
    db = get_db()
    await _ensure_level_unlocked(db, user, level_id)
    user_id = user["id"]

    # Check if already marked read (no double credit)
    progress = await db.learning_progress.find_one(
        {"user_id": user_id, "level_number": level_id}
    )

    if progress and progress.get("lesson_read"):
        return {
            "message": "Lesson already marked as read",
            "credits_earned": 0,
            "progress": {"lesson_read": True}
        }

    credits = CREDIT_VALUES.get("lesson_complete", 10)

    await db.learning_progress.update_one(
        {"user_id": user_id, "level_number": level_id},
        {
            "$set": {"lesson_read": True},
            "$inc": {"credits_earned": credits},
            "$setOnInsert": {
                "user_id": user_id,
                "level_number": level_id,
                "status": "in_progress",
                "started_at": datetime.utcnow(),
                "quiz_scores": [],
                "assignment": {},
            }
        },
        upsert=True
    )

    await add_credits(user_id, credits, f"Lesson Read Level {level_id}")

    try:
        await analytics_service.update_daily_stats_after_activity(
            user_id=user_id,
            activity_type="lesson",
            data={"credits": credits},
            db=db,
        )
    except Exception as _ae:
        print(f"⚠️ Analytics lesson update failed: {_ae}")

    return {
        "message": "Lesson marked as read",
        "credits_earned": credits,
        "progress": {"lesson_read": True}
    }


# ─── Submit Quiz ──────────────────────────────────────────────
@router.post("/quiz/{level_id}")
async def submit_quiz(level_id: int, data: SubmitQuizRequest, user=Depends(get_current_user)):
    db = get_db()
    await _ensure_level_unlocked(db, user, level_id)
    
    # Load quiz answers
    quiz_file = QUIZZES_DIR / f"quiz_{level_id:02d}.json"
    if not quiz_file.exists():
        # Try loading from lesson file
        lesson_file = LESSONS_DIR / f"level_{level_id:02d}.json"
        if not lesson_file.exists():
            raise HTTPException(status_code=404, detail="Quiz not found")
        with open(lesson_file, "r", encoding="utf-8") as f:
            lesson = json.load(f)
        quiz_questions = lesson.get("quiz", {}).get("questions", [])
    else:
        with open(quiz_file, "r", encoding="utf-8") as f:
            quiz_data = json.load(f)
        quiz_questions = quiz_data.get("questions", [])
    
    questions_map = {q["id"]: q for q in quiz_questions}
    seen_qids = set()
    for ans in data.answers:
        if ans.question_id in seen_qids:
            raise HTTPException(status_code=400, detail=f"Duplicate answer for question_id {ans.question_id}.")
        seen_qids.add(ans.question_id)
    expected_qids = set(questions_map.keys())
    if seen_qids != expected_qids:
        raise HTTPException(
            status_code=400,
            detail=f"Submit answers for all {len(expected_qids)} unique quiz questions.",
        )

    # Score
    results = []
    correct_count = 0
    
    for answer in data.answers:
        q = questions_map[answer.question_id]
        
        is_correct = answer.selected == q["correct"]
        if is_correct:
            correct_count += 1
        
        results.append({
            "question_id": answer.question_id,
            "selected": answer.selected,
            "correct": q["correct"],
            "is_correct": is_correct,
            "explanation": q.get("explanation", "")
        })
    
    total = len(expected_qids)
    score_pct = (correct_count / total * 100) if total > 0 else 0

    # Prevent repeat credit farming on retries: award only net delta above previous best tier
    existing_lp = await db.learning_progress.find_one({"user_id": user["id"], "level_number": level_id})
    prev_scores = (existing_lp or {}).get("quiz_scores", [])
    prev_best_pct = max(
        ((q.get("score", 0) / max(q.get("total", 1), 1)) * 100.0 for q in prev_scores),
        default=-1.0,
    )
    prev_awarded = 0
    if prev_best_pct >= 100:
        prev_awarded = CREDIT_VALUES["quiz_perfect"]
    elif prev_best_pct >= 70:
        prev_awarded = CREDIT_VALUES["quiz_pass"]

    earned_tier = 0
    if score_pct >= 100:
        earned_tier = CREDIT_VALUES["quiz_perfect"]
    elif score_pct >= 70:
        earned_tier = CREDIT_VALUES["quiz_pass"]
    credits = max(0, earned_tier - prev_awarded)
    
    # Save to DB
    quiz_record = {
        "quiz_id": f"quiz_{level_id}",
        "score": correct_count,
        "total": total,
        "time_taken_sec": 0
    }
    
    await db.learning_progress.update_one(
        {"user_id": user["id"], "level_number": level_id},
        {
            "$push": {"quiz_scores": quiz_record},
            "$inc": {"credits_earned": credits},
            "$setOnInsert": {
                "user_id": user["id"],
                "level_number": level_id,
                "status": "in_progress",
                "started_at": datetime.utcnow(),
                "assignment": {},
            },
        },
        upsert=True,
    )
    
    if credits > 0:
        await add_credits(user["id"], credits, f"Quiz Level {level_id}")

    # Analytics tracking
    try:
        db2 = get_db()
        await analytics_service.update_daily_stats_after_activity(
            user_id=user["id"], activity_type="quiz",
            data={"score": correct_count, "total": total, "credits": credits},
            db=db2
        )
    except Exception as _ae:
        print(f"⚠️ Analytics quiz update failed: {_ae}")

    return {
        "results": results,
        "score": correct_count,
        "total": total,
        "percentage": round(score_pct),
        "credits_earned": credits,
        "passed": score_pct >= 70
    }


# ─── Submit Assignment ────────────────────────────────────────
@router.post("/assignment/{level_id}")
async def submit_assignment(level_id: int, data: SubmitAssignmentRequest, user=Depends(get_current_user)):
    db = get_db()
    await _ensure_level_unlocked(db, user, level_id)
    user_id = user["id"]
    user_level = user.get("profile", {}).get("current_level", 1)
    existing_progress = await db.learning_progress.find_one({"user_id": user_id, "level_number": level_id})
    was_completed = bool(existing_progress and existing_progress.get("status") == "completed")
    has_lesson_read = bool(existing_progress and existing_progress.get("lesson_read"))
    has_passed_quiz = any(
        (q.get("score", 0) / max(q.get("total", 1), 1)) >= 0.7
        for q in (existing_progress or {}).get("quiz_scores", [])
    )
    if not (has_lesson_read and has_passed_quiz):
        raise HTTPException(
            status_code=403,
            detail="Complete the lesson and pass the level quiz (>=70%) before submitting the assignment.",
        )
    
    # Determine level name from the assignment's level
    if level_id <= 10:
        level_name = "beginner"
    elif level_id <= 20:
        level_name = "intermediate"
    else:
        level_name = "advanced"
    
    # Use checker service to analyze the assignment
    analysis = await check_text(
        text=data.text,
        mode="practice_analysis",
        context="assignment",
        user_level=level_name,
        user_id=user_id
    )
    
    # Calculate score
    errors = analysis.get("errors", [])
    # Simple scoring: fewer errors = higher score
    sentences = [s.strip() for s in data.text.split('.') if s.strip()]
    total = max(len(sentences), 1)
    error_count = len(errors)
    correct = max(total - error_count, 0)
    
    # Build review
    review = []
    for error in errors:
        review.append({
            "sentence": error.get("original", ""),
            "correct": False,
            "error": f"{error.get('original', '')} → {error.get('correction', '')}",
            "explanation": error.get("explanation", "")
        })
    
    # Calculate credits (do not re-award on repeat completions)
    if was_completed:
        credits = 0
    else:
        credits = CREDIT_VALUES["submit_assignment"]
        if error_count == 0:
            credits = CREDIT_VALUES["perfect_assignment"]
    
    # Save to DB
    assignment_record = {
        "submitted": True,
        "text": data.text,
        "score": correct,
        "total": total,
        "review": review,
        "submitted_at": datetime.utcnow()
    }
    
    await db.learning_progress.update_one(
        {"user_id": user_id, "level_number": level_id},
        {
            "$set": {
                "assignment": assignment_record,
                "status": "completed",
                "completed_at": datetime.utcnow()
            },
            "$inc": {"credits_earned": credits},
            "$setOnInsert": {
                "user_id": user_id,
                "level_number": level_id,
                "started_at": datetime.utcnow(),
                "quiz_scores": [],
            },
        },
        upsert=True,
    )
    
    # Update user level if they completed this one
    if level_id >= user_level:
        await db.users.update_one(
            {"_id": ObjectId(user_id)},
            {"$set": {"profile.current_level": min(level_id + 1, 30)}}
        )
    
    if credits > 0:
        await add_credits(user_id, credits, f"Assignment Level {level_id}")

    # Analytics tracking
    try:
        from datetime import date
        db2 = get_db()
        error_counts = analytics_service.count_errors_by_type(errors)
        week_start = (date.today() - __import__('datetime').timedelta(days=date.today().weekday())).isoformat()
        await analytics_service.update_daily_stats_after_activity(
            user_id=user_id, activity_type="assignment",
            data={"credits": credits, "total_errors": len(errors), "error_counts": error_counts},
            db=db2
        )
        today = date.today()
        await analytics_service.aggregate_weekly_stats(user_id, week_start, db2)
        await analytics_service.aggregate_monthly_stats(user_id, today.month, today.year, db2)
    except Exception as _ae:
        print(f"⚠️ Analytics assignment update failed: {_ae}")

    if not was_completed:
        topic = (
            (existing_progress or {}).get("topic")
            or f"Level {level_id}"
        )
        await create_notification(
            user_id=user_id,
            notif_type="level_complete",
            title="✅ Level Completed!",
            message=f"You completed Level {level_id}: {topic}. +{credits} credits earned!",
            icon="✅",
            action_url="/learn",
            metadata={"level": level_id, "credits": credits},
        )
    
    return {
        "review": review,
        "score": correct,
        "total": total,
        "credits_earned": credits,
        "analysis": analysis
    }
