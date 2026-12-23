"""
routes/analytics.py — Analytics & Dashboard Routes
Expanded /dashboard endpoint returns ALL 8 sections in one call.
"""

from fastapi import APIRouter, Depends
from datetime import datetime, timedelta
from pathlib import Path
from bson import ObjectId
from collections import defaultdict

from config import get_db, REPORTING_TIMEZONE
from services.time_utils import reporting_today_str, reporting_day_bounds_utc
from middleware.auth_middleware import get_current_user
from services.pattern_service import get_error_summary, get_badges
from models.schemas import UpdateSettingsRequest

router = APIRouter()


# ─── Helper ──────────────────────────────────────────────────
def _is_scored_practice(rec: dict) -> bool:
    if rec.get("review_status") == "unscored":
        return False
    if not isinstance(rec.get("overall_score"), (int, float)):
        return False
    if rec.get("fallback_used") is True and rec.get("review_status") != "instructor_verified":
        return False
    return True


async def _calculate_accuracy(user_id: str) -> float:
    db = get_db()
    scores = []

    learning = await db.learning_progress.find(
        {"user_id": user_id}
    ).to_list(length=200)

    for l in learning:
        for q in l.get("quiz_scores", []):
            if q.get("total", 0) > 0:
                scores.append(q["score"] / q["total"] * 100)

    practice = await db.practice_records.find(
        {"user_id": user_id}
    ).to_list(length=200)

    for p in practice:
        if _is_scored_practice(p):
            scores.append(float(p["overall_score"]) * 10)

    if not scores:
        return 0.0
    return round(sum(scores) / len(scores), 1)


def _time_label(dt: datetime) -> str:
    """Format datetime as readable time string."""
    if not dt:
        return ""
    return dt.strftime("%I:%M %p").lstrip("0")


def _day_label(dt: datetime) -> str:
    return dt.strftime("%a") if dt else ""


def _safe_get(doc: dict, *path, default=0):
    """Safely get nested dict values without raising KeyError."""
    current = doc
    for key in path:
        if not isinstance(current, dict):
            return default
        current = current.get(key)
        if current is None:
            return default
    return current


def _daily_minutes(doc: dict) -> int:
    """Return best-effort daily minutes from daily_stats doc.

    Supports older docs where totals.total_time_minutes may be missing.
    """
    explicit_total = _safe_get(doc, "totals", "total_time_minutes", default=None)
    if isinstance(explicit_total, (int, float)):
        return int(explicit_total)

    learning_minutes = _safe_get(doc, "learning", "time_spent_minutes", default=0)
    practice_minutes = _safe_get(doc, "practice", "time_spent_minutes", default=0)

    learning_val = learning_minutes if isinstance(learning_minutes, (int, float)) else 0
    practice_val = practice_minutes if isinstance(practice_minutes, (int, float)) else 0
    return int(learning_val + practice_val)


def _max_available_lesson_level(default: int = 1) -> int:
    """Return the highest lesson level that currently exists in backend/data/lessons."""
    lessons_dir = Path(__file__).resolve().parents[1] / "data" / "lessons"
    levels = []
    try:
        for lesson_file in lessons_dir.glob("level_*.json"):
            suffix = lesson_file.stem.split("_")[-1]
            if suffix.isdigit():
                levels.append(int(suffix))
    except OSError:
        return default
    return max(levels) if levels else default


# ─── FULL DASHBOARD (one call, 8 sections) ───────────────────
@router.get("/dashboard")
async def get_dashboard(user=Depends(get_current_user)):
    db = get_db()
    user_id = user["id"]
    profile = user.get("profile", {})
    now = datetime.utcnow()
    today_str = reporting_today_str(now)
    today_start, _today_end = reporting_day_bounds_utc(today_str, utc_now=now)
    week_ago = now - timedelta(days=7)
    max_content_level = _max_available_lesson_level()
    profile_level = profile.get("current_level", 1)
    display_level = min(profile_level, max_content_level)

    # ── 1. Greeting ─────────────────────────────────────────
    greeting = {
        "name": user.get("name", "Student"),
        "streak": profile.get("current_streak", 0),
        "best_streak": profile.get("best_streak", 0),
    }

    # ── 2. Stat Cards ────────────────────────────────────────
    accuracy = await _calculate_accuracy(user_id)

    # Words written (sum word_count from practice_records + projects)
    practice_words_agg = await db.practice_records.aggregate([
        {"$match": {"user_id": user_id}},
        {"$group": {"_id": None, "total": {"$sum": "$word_count"}}}
    ]).to_list(length=1)
    practice_words = practice_words_agg[0]["total"] if practice_words_agg else 0

    project_words_agg = await db.projects.aggregate([
        {"$match": {"user_id": user_id}},
        {"$group": {"_id": None, "total": {"$sum": "$word_count"}}}
    ]).to_list(length=1)
    project_words = project_words_agg[0]["total"] if project_words_agg else 0
    total_words = practice_words + project_words

    # Time today (minutes) — approximate from learning + practice today
    lessons_today = await db.learning_progress.count_documents({
        "user_id": user_id,
        "started_at": {"$gte": today_start}
    })
    practice_today_docs = await db.practice_records.find({
        "user_id": user_id,
        "submitted_at": {"$gte": today_start}
    }).to_list(length=50)

    today_stat = await db.daily_stats.find_one({"user_id": user_id, "date": today_str}) or {}
    time_is_estimated = bool(_safe_get(today_stat, "totals", "estimated_time_used", default=False))
    minutes_learning = round(float(_safe_get(today_stat, "learning", "time_spent_minutes", default=0)), 1)
    minutes_practice = round(float(_safe_get(today_stat, "practice", "time_spent_minutes", default=0)), 1)
    if minutes_practice == 0 and practice_today_docs:
        est_practice = 0.0
        for p in practice_today_docs:
            active_secs = ((p.get("originality_telemetry") or {}).get("active_typing_seconds") or 0)
            if active_secs > 0:
                est_practice += round(active_secs / 60.0, 2)
            else:
                est_practice += round(max(2.0, float(p.get("word_count", 0) or 0) / 25.0), 1)
                time_is_estimated = True
        minutes_practice = round(est_practice, 1)
    minutes_project = 0
    minutes_total = round(minutes_learning + minutes_practice + minutes_project, 1)

    # Credits earned this week (practice + learning lessons/quizzes/assignments)
    practice_week = await db.practice_records.find({
        "user_id": user_id,
        "submitted_at": {"$gte": week_ago}
    }).to_list(length=100)
    learning_week_for_credits = await db.learning_progress.find({
        "user_id": user_id,
        "$or": [
            {"started_at": {"$gte": week_ago}},
            {"completed_at": {"$gte": week_ago}},
            {"updated_at": {"$gte": week_ago}},
        ]
    }).to_list(length=50)
    learning_credits_week = 0
    for lp in learning_week_for_credits:
        if lp.get("credits_earned"):
            learning_credits_week += int(lp.get("credits_earned", 0))
        else:
            if lp.get("lesson_read") or lp.get("read_sections"):
                learning_credits_week += 10
            if lp.get("quiz_completed"):
                learning_credits_week += 15
            if lp.get("assignment_submitted"):
                learning_credits_week += 15
    credits_this_week = sum(p.get("credits_earned", 0) for p in practice_week) + learning_credits_week
    total_profile_credits = int(profile.get("total_credits", 0) or 0)
    if credits_this_week > total_profile_credits and total_profile_credits > 0:
        credits_this_week = total_profile_credits

    stats = {
        "level": {
            "current": display_level,
            "total": 30,
            "change": "+1 this week" if credits_this_week > 0 else "No change"
        },
        "credits": {
            "total": profile.get("total_credits", 0),
            "rank": profile.get("rank", "Beginner Writer"),
            "change": f"+{credits_this_week} this week"
        },
        "accuracy": {
            "percentage": accuracy,
        },
        "streak": {
            "current": profile.get("current_streak", 0),
            "best": profile.get("best_streak", 0),
        },
        "words": {
            "total": total_words,
        },
        "time_today": {
            "total": minutes_total,
            "learning": minutes_learning,
            "practice": minutes_practice,
            "project": minutes_project,
            "is_estimated": time_is_estimated,
        }
    }

    # ── 3. Continue Learning ─────────────────────────────────
    in_progress = await db.learning_progress.find_one({
        "user_id": user_id,
        "status": "in_progress"
    }, sort=[("started_at", -1)])

    if in_progress and in_progress.get("level_number", 1) > max_content_level:
        in_progress = await db.learning_progress.find_one({
            "user_id": user_id,
            "status": "in_progress",
            "level_number": {"$lte": max_content_level}
        }, sort=[("level_number", -1), ("started_at", -1)])

    continue_learning = None
    if in_progress:
        lesson_level = min(in_progress.get("level_number", 1), max_content_level)
        lesson_doc = await db.lessons.find_one({"level_id": lesson_level})
        step_done = (1 if in_progress.get("lesson_read") else 0) + (1 if in_progress.get("quiz_completed") else 0) + (1 if in_progress.get("assignment_submitted") else 0)
        progress_pct = min(int((step_done / 3) * 100), 95)
        next_label = "Assignment" if in_progress.get("quiz_completed") else ("Quiz" if in_progress.get("lesson_read") else "Lesson")
        topic_name = in_progress.get("topic") or (lesson_doc.get("title") if lesson_doc else f"Level {lesson_level}")
        continue_learning = {
            "level": lesson_level,
            "topic": topic_name,
            "next_up": f"{next_label} on {topic_name}",
            "progress": progress_pct
        }
    else:
        next_level = min(display_level, max_content_level)
        lesson_doc = await db.lessons.find_one({"level_id": next_level})
        topic_name = lesson_doc.get("title") if lesson_doc else None
        if not topic_name:
            try:
                import json as _json
                from pathlib import Path as _Path
                lp_file = _Path(__file__).resolve().parent.parent / "data" / "lessons" / f"level_{next_level:02d}.json"
                if lp_file.exists():
                    topic_name = _json.loads(lp_file.read_text(encoding="utf-8")).get("title")
            except Exception:
                topic_name = None
        topic_name = topic_name or f"Level {next_level} Lesson"
        continue_learning = {
            "level": next_level,
            "topic": topic_name,
            "next_up": f"Read Lesson & Pass Quiz",
            "progress": 0
        }

    # ── 4. Today's Activity Feed ───────────────────────────
    activity = []

    # Lessons today
    learning_today = await db.learning_progress.find({
        "user_id": user_id,
        "started_at": {"$gte": today_start}
    }).sort("started_at", -1).limit(3).to_list(length=3)

    for l in learning_today:
        status = l.get("status", "in_progress")
        activity.append({
            "text": f"{'Completed' if status == 'completed' else 'Started'} Level {l.get('level_number', '?')}: {l.get('topic', 'Lesson')}",
            "time": _time_label(l.get("started_at")),
            "type": "success" if status == "completed" else "practice",
            "sort_key": l.get("started_at", now)
        })

    # Practice today
    for p in practice_today_docs[:3]:
        label = str(p.get("task_type", "Practice")).replace("_", " ").title()
        stage_lbl = "Revision" if p.get("attempt_stage") == "revision" else "Draft"
        attempt_num = p.get("attempt_number") or (2 if stage_lbl == "Revision" else 1)
        stage_tag = f"{stage_lbl} {attempt_num}"
        if _is_scored_practice(p):
            text = f"{label} Practice ({stage_tag}) · Score {p['overall_score']}/10"
        else:
            text = f"{label} Practice ({stage_tag}) · Pending review"
        activity.append({
            "text": text,
            "time": _time_label(p.get("submitted_at")),
            "type": "practice",
            "sort_key": p.get("submitted_at", now)
        })

    # Badges today
    badges_today = await db.badges.find({
        "user_id": user_id,
        "earned_at": {"$gte": today_start}
    }).to_list(length=3)
    for b in badges_today:
        activity.append({
            "text": f"Badge Unlocked: {b.get('badge_name', 'Badge')}!",
            "time": _time_label(b.get("earned_at")),
            "type": "badge",
            "sort_key": b.get("earned_at", now)
        })

    activity.sort(key=lambda x: x.get("sort_key", now), reverse=True)
    # Remove sort_key before sending
    for a in activity:
        a.pop("sort_key", None)

    if not activity:
        activity = [{"text": "No activity yet today — start learning!", "time": "", "type": "info"}]

    # ── 5. This Week Stats ────────────────────────────────
    lessons_week = await db.learning_progress.count_documents({
        "user_id": user_id, "started_at": {"$gte": week_ago}
    })
    lessons_completed_week = await db.learning_progress.count_documents({
        "user_id": user_id, "status": "completed", "completed_at": {"$gte": week_ago}
    })

    # Quizzes passed (from learning_progress quiz_scores this week)
    learning_week_docs = await db.learning_progress.find({
        "user_id": user_id,
        "started_at": {"$gte": week_ago}
    }).to_list(length=50)
    quizzes_passed = sum(
        1 for l in learning_week_docs
        for q in l.get("quiz_scores", [])
        if q.get("score", 0) / max(q.get("total", 1), 1) >= 0.7
    )

    practice_count_week = len(practice_week)
    words_week = sum(p.get("word_count", 0) for p in practice_week)

    # Errors fixed (frequency sum from error_patterns updated this week)
    errors_week_agg = await db.error_patterns.aggregate([
        {"$match": {"user_id": user_id, "last_occurred": {"$gte": week_ago}}},
        {"$group": {"_id": None, "total": {"$sum": "$frequency"}}}
    ]).to_list(length=1)
    errors_fixed = errors_week_agg[0]["total"] if errors_week_agg else 0

    this_week = {
        "lessons": lessons_week,
        "quizzes": quizzes_passed,
        "practice": practice_count_week,
        "errors_fixed": errors_fixed,
        "words": words_week,
        "credits": credits_this_week,
    }

    # ── 6. Weak Areas ─────────────────────────────────────
    raw_errors = await db.error_patterns.find(
        {"user_id": user_id}
    ).sort("frequency", -1).to_list(length=100)

    SUGGESTIONS = {
        "spelling":     "Try the Spelling practice tasks",
        "grammar":      "Review grammar lessons in Learning Hub",
        "punctuation":  "Check punctuation exercises",
        "homophone":    "Try the Homophones practice task",
        "word_choice":  "Review vocabulary in Learning Hub",
    }
    NEUTRAL_EXAMPLES = {
        "spelling":    "Spelling consistency",
        "grammar":     "Subject-verb & tense",
        "punctuation": "Punctuation placement",
        "homophone":   "Homophone accuracy",
        "word_choice": "Word choice & clarity",
    }

    grouped_errors = {}
    for e in raw_errors:
        err_type = str(e.get("error_type") or "spelling").strip().lower()
        freq = int(e.get("frequency") or 1)
        orig = (e.get("original_word") or e.get("example_word") or "").strip()
        corr = (e.get("correct_word") or e.get("corrected_word") or e.get("correction") or "").strip()
        if orig and not any(ch.isalpha() for ch in orig):
            orig = ""
        real_example = f"{orig} → {corr}" if (orig and corr and orig.lower() != corr.lower()) else (orig or "")
        if err_type not in grouped_errors:
            grouped_errors[err_type] = {"count": 0, "example": real_example}
        grouped_errors[err_type]["count"] += freq
        if not grouped_errors[err_type]["example"] and real_example:
            grouped_errors[err_type]["example"] = real_example

    top_grouped = sorted(grouped_errors.items(), key=lambda kv: kv[1]["count"], reverse=True)[:3]

    weak_areas = []
    for err_type, info in top_grouped:
        freq = info["count"]
        weak_areas.append({
            "type": err_type.replace("_", " ").title(),
            "count": freq,
            "severity": "high" if freq >= 5 else "medium",
            "example": info["example"] or NEUTRAL_EXAMPLES.get(err_type, "Recurring writing pattern"),
            "suggestion": SUGGESTIONS.get(err_type, "Keep practicing!")
        })

    # ── 7. Accuracy Chart (last 7 days) ────────────────────
    # Group practice scores by day
    all_practice = await db.practice_records.find({
        "user_id": user_id,
        "submitted_at": {"$gte": week_ago}
    }).sort("submitted_at", 1).to_list(length=200)

    day_scores = defaultdict(list)
    for p in all_practice:
        submitted = p.get("submitted_at")
        if submitted and _is_scored_practice(p):
            day_key = submitted.strftime("%a")
            day_scores[day_key].append(float(p["overall_score"]) * 10)

    # Build chart for last 7 days in order
    chart = []
    for i in range(6, -1, -1):
        day = now - timedelta(days=i)
        label = day.strftime("%a")
        scores_on_day = day_scores.get(label, [])
        avg = round(sum(scores_on_day) / len(scores_on_day)) if scores_on_day else 0
        chart.append({"day": label, "accuracy": avg})

    # ── 8. Badges ─────────────────────────────────────────
    all_badges = await get_badges(user_id)
    earned = [b for b in all_badges if b["earned"]]
    unearned = [b for b in all_badges if not b["earned"]]

    # Next badge progress (use streak-based for "on_fire" or first unearned)
    next_badge = None
    streak_now = profile.get("current_streak", 0)
    for b in unearned:
        if b["badge_id"] == "on_fire":
            next_badge = {
                "name": b["badge_name"],
                "description": b["description"],
                "current": streak_now,
                "required": 7,
                "percentage": min(int(streak_now / 7 * 100), 99)
            }
            break
    if not next_badge and unearned:
        b = unearned[0]
        next_badge = {"name": b["badge_name"], "description": b["description"],
                      "current": 0, "required": 1, "percentage": 0}

    badges_section = {
        "recent": [
            {"name": b["badge_name"], "earned": b.get("earned_at", ""), "badge_id": b["badge_id"]}
            for b in sorted(earned, key=lambda x: x.get("earned_at") or datetime.min, reverse=True)[:3]
        ],
        "next": next_badge
    }

    # ── 9. AI Communication Lab summary (isolated from Writing Lab rubric) ──
    from services.ai_lab_service import load_missions as _load_ai_missions
    ai_missions_total = len(_load_ai_missions())
    ai_attempts = await db.ai_lab_attempts.find({"user_id": user_id}).sort("updated_at", -1).to_list(length=100)
    ai_runs_count = await db.ai_lab_runs.count_documents({"user_id": user_id})
    ai_patterns_count = await db.ai_lab_patterns.count_documents({"user_id": user_id})
    submitted_by_mission = {}
    for a in ai_attempts:
        mid = a.get("mission_id")
        if a.get("status") == "submitted" and mid and mid not in submitted_by_mission:
            submitted_by_mission[mid] = a
    ai_scores = []
    privacy_clean = 0
    for a in submitted_by_mission.values():
        cap = (a.get("evaluation") or {}).get("learner_capability") or {}
        sc = cap.get("weighted_score_100")
        if isinstance(sc, (int, float)):
            ai_scores.append(float(sc))
        if not cap.get("privacy_needs_review", False):
            privacy_clean += 1
    ai_lab_summary = {
        "missions_completed": len(submitted_by_mission),
        "missions_total": ai_missions_total,
        "avg_score_100": round(sum(ai_scores) / len(ai_scores), 1) if ai_scores else None,
        "latest_score_100": ai_scores[0] if ai_scores else None,
        "total_runs": ai_runs_count,
        "saved_patterns": ai_patterns_count,
        "privacy_clean_rate_pct": round((privacy_clean / len(submitted_by_mission)) * 100) if submitted_by_mission else None,
    }

    return {
        "greeting": greeting,
        "stats": stats,
        "continue_learning": continue_learning,
        "todays_activity": activity[:8],
        "this_week": this_week,
        "weak_areas": weak_areas,
        "accuracy_chart": chart,
        "badges": badges_section,
        "ai_lab_summary": ai_lab_summary,
    }


# ─── Analytics Overview — Full 8-Section Response ────────────
@router.get("/overview")
async def get_analytics(period: str = "weekly", user=Depends(get_current_user)):
    """
    Full analytics page data — all 8 sections in one call.
    period: daily | weekly | monthly
    """
    db = get_db()
    user_id = user["id"]
    profile = user.get("profile", {})

    # ── Pull all practice records ────────────────────────────
    all_practice = await db.practice_records.find(
        {"user_id": user_id}
    ).sort("submitted_at", 1).to_list(200)

    period_docs = []
    period_label = "Last 8 weeks"

    # ── Accuracy graph (period-aware) ────────────────────────
    if period == "daily":
        from datetime import date
        dates = [(datetime.utcnow() - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(6, -1, -1)]
        daily_docs = await db.daily_stats.find(
            {"user_id": user_id, "date": {"$in": dates}}
        ).to_list(7)
        period_docs = daily_docs
        period_label = "Last 7 days"
        daily_map = {d["date"]: d for d in daily_docs}
        accuracy_graph = [
            {
                "label": d[5:],
                "accuracy": _safe_get(daily_map.get(d, {}), "totals", "accuracy_percentage", default=0),
                "practice_avg": _safe_get(daily_map.get(d, {}), "practice", "average_score", default=0) * 10,
                "lessons": _safe_get(daily_map.get(d, {}), "learning", "lessons_completed", default=0)
            }
            for d in dates
        ]
    elif period == "monthly":
        monthly_docs = await db.monthly_stats.find(
            {"user_id": user_id}
        ).sort([("year", -1), ("month", -1)]).limit(6).to_list(6)
        monthly_docs.reverse()
        period_docs = monthly_docs
        period_label = "Last 6 months"
        import calendar as _cal
        accuracy_graph = [
            {
                "label": f"{_cal.month_abbr[m['month']]} {m['year']}",
                "accuracy": _safe_get(m, "totals", "avg_accuracy", default=0),
                "practice_avg": _safe_get(m, "practice", "avg_score", default=0) * 10,
                "lessons": _safe_get(m, "learning", "lessons_completed", default=0)
            }
            for m in monthly_docs
        ]
        if not accuracy_graph:
            accuracy_graph = _practice_trend_graph(all_practice)
    else:  # weekly
        weekly_docs = await db.weekly_stats.find(
            {"user_id": user_id}
        ).sort("week_start", -1).limit(8).to_list(8)
        weekly_docs.reverse()
        period_docs = weekly_docs
        period_label = "Last 8 weeks"
        accuracy_graph = [
            {
                "label": f"W{i+1}",
                "accuracy": _safe_get(w, "totals", "avg_daily_accuracy", default=0),
                "practice_avg": _safe_get(w, "practice", "avg_score", default=0) * 10,
                "lessons": _safe_get(w, "learning", "lessons_completed", default=0)
            }
            for i, w in enumerate(weekly_docs)
        ]
        if not accuracy_graph:
            accuracy_graph = _practice_trend_graph(all_practice)

    # ── Error analysis ───────────────────────────────────────
    all_errors = await db.error_patterns.find({"user_id": user_id}).to_list(200)
    top_errors_raw = sorted(all_errors, key=lambda e: e.get("frequency", 0), reverse=True)[:5]

    error_type_totals = defaultdict(int)
    for e in all_errors:
        error_type_totals[e.get("error_type", "other")] += e.get("frequency", 0)
    total_err_count = sum(error_type_totals.values())
    error_distribution = [
        {
            "name": k, "value": v,
            "percentage": round(v / total_err_count * 100, 1) if total_err_count > 0 else 0
        }
        for k, v in error_type_totals.items()
    ]

    top_errors = [
        {
            "rank": i + 1,
            "error": e.get("original_word", e.get("word", "?")),
            "type": e.get("error_type", "spelling"),
            "count": e.get("frequency", 0),
            "status": "improving" if e.get("frequency", 0) < 3 else "active"
        }
        for i, e in enumerate(top_errors_raw)
    ]

    # ── Learning progress ────────────────────────────────────
    all_progress = await db.learning_progress.find({"user_id": user_id}).to_list(30)
    completed = [p for p in all_progress if p.get("status") == "completed"]
    beginner_done = len([p for p in completed if p.get("level_number", 0) <= 10])
    intermediate_done = len([p for p in completed if 11 <= p.get("level_number", 0) <= 20])
    advanced_done = len([p for p in completed if p.get("level_number", 0) >= 21])

    quiz_performance = []
    for p in sorted(completed, key=lambda x: x.get("level_number", 0))[-10:]:
        best_pct = None
        for q in p.get("quiz_scores", []):
            total_q = q.get("total", 0)
            if total_q > 0:
                pct = round(q.get("score", 0) / total_q * 100, 0)
                best_pct = pct if best_pct is None else max(best_pct, pct)
        if best_pct is not None:
            quiz_performance.append({"level": f"L{p.get('level_number', 0)}", "score_percentage": best_pct})

    # ── Practice performance (exclude unscored from 0/10 averages) ──
    scored_practice = [p for p in all_practice if _is_scored_practice(p)]
    unscored_count = len(all_practice) - len(scored_practice)
    practice_scores_trend = [
        {"label": f"T{i+1}", "score": float(p["overall_score"])}
        for i, p in enumerate(scored_practice[-10:])
    ]
    task_type_breakdown: dict = {}
    for p in all_practice:
        ttype = p.get("task_type", "general")
        entry = task_type_breakdown.setdefault(ttype, {"scores": [], "count": 0, "unscored_count": 0})
        entry["count"] += 1
        if _is_scored_practice(p):
            entry["scores"].append(float(p["overall_score"]))
        else:
            entry["unscored_count"] += 1
    task_type_stats = [
        {
            "type": k,
            "avg_score": round(sum(v["scores"]) / len(v["scores"]), 1) if v["scores"] else None,
            "count": v["count"],
            "scored_count": len(v["scores"]),
            "unscored_count": v["unscored_count"],
        }
        for k, v in task_type_breakdown.items()
    ]

    # ── Heatmap (last 365 days) ─────────────────────────────
    all_daily = await db.daily_stats.find({"user_id": user_id}).sort("date", -1).limit(365).to_list(365)
    heatmap_data = {
        d.get("date"): _daily_minutes(d)
        for d in all_daily
        if d.get("date")
    }
    total_time = sum(_daily_minutes(d) for d in all_daily)
    learning_time = sum(_safe_get(d, "learning", "time_spent_minutes", default=0) for d in all_daily)
    practice_time_sum = sum(_safe_get(d, "practice", "time_spent_minutes", default=0) for d in all_daily)

    # ── Daily time bars (last 7 days) ───────────────────────
    from datetime import date as _date
    last7 = [(datetime.utcnow() - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(6, -1, -1)]
    daily_time_bars = [
        {"day": d[5:], "minutes": heatmap_data.get(d, 0)}
        for d in last7
    ]

    # ── Badges ───────────────────────────────────────────────
    ALL_BADGE_DEFS = [
        {"badge_id": "first_steps",   "name": "First Steps",      "requirement": "Complete first lesson",           "credits_needed": 10},
        {"badge_id": "bookworm",      "name": "Bookworm",          "requirement": "Complete 10 lessons",             "credits_needed": 100},
        {"badge_id": "writer_badge",  "name": "Writer",            "requirement": "Complete 10 practice tasks",      "credits_needed": 250},
        {"badge_id": "on_fire",       "name": "On Fire",           "requirement": "7-day streak",                    "credits_needed": 300},
        {"badge_id": "sharpshooter",  "name": "Sharpshooter",      "requirement": "5 perfect quiz scores",           "credits_needed": 400},
        {"badge_id": "scholar",       "name": "Scholar",           "requirement": "Reach Level 15",                  "credits_needed": 500},
        {"badge_id": "perfectionist", "name": "Perfectionist",     "requirement": "3 practice scores of 10/10",      "credits_needed": 750},
        {"badge_id": "champion",      "name": "Grammar Champion",  "requirement": "Reach Level 25",                  "credits_needed": 1000},
        {"badge_id": "master",        "name": "Master",            "requirement": "Complete all 30 levels",          "credits_needed": 2000},
        {"badge_id": "legend",        "name": "Legend",            "requirement": "All badges + 90% accuracy",       "credits_needed": 5000},
    ]

    all_badges_earned = await db.badges.find({"user_id": user_id}).sort("earned_at", 1).to_list(20)
    earned_ids = {b["badge_id"] for b in all_badges_earned}
    next_badges = [b for b in ALL_BADGE_DEFS if b["badge_id"] not in earned_ids][:2]

    # Credits growth (cumulative weekly)
    weekly_for_credits = await db.weekly_stats.find({"user_id": user_id}).sort("week_start", 1).limit(8).to_list(8)
    running = 0
    credits_growth = []
    for i, w in enumerate(weekly_for_credits, 1):
        running += _safe_get(w, "totals", "total_credits", default=0)
        credits_growth.append({"label": f"W{i}", "credits": running})

    badge_timeline = []
    for b in all_badges_earned:
        earned_at_val = b.get("earned_at")
        badge_timeline.append({
            "badge_id": b.get("badge_id", ""),
            "name": b.get("badge_name", ""),
            "earned_at": earned_at_val.isoformat() if isinstance(earned_at_val, datetime) else str(earned_at_val or ""),
            "description": b.get("description", "")
        })

    # ── Comparison: this week vs last week ───────────────────
    today_dt = _date.today()
    wstart = (today_dt - timedelta(days=today_dt.weekday())).isoformat()
    pwstart = (today_dt - timedelta(days=today_dt.weekday() + 7)).isoformat()
    this_week = await db.weekly_stats.find_one({"user_id": user_id, "week_start": wstart})
    last_week = await db.weekly_stats.find_one({"user_id": user_id, "week_start": pwstart})

    def _cmp(curr, prev):
        diff = round(curr - prev, 2)
        return {"current": curr, "previous": prev, "diff": diff, "direction": "up" if diff > 0 else ("down" if diff < 0 else "same")}

    comparison = {}
    if this_week and last_week:
        comparison = {
            "accuracy":     _cmp(_safe_get(this_week, "totals", "avg_daily_accuracy", default=0), _safe_get(last_week, "totals", "avg_daily_accuracy", default=0)),
            "errors":       _cmp(_safe_get(this_week, "errors", "total_made", default=0), _safe_get(last_week, "errors", "total_made", default=0)),
            "practice_avg": _cmp(_safe_get(this_week, "practice", "avg_score", default=0), _safe_get(last_week, "practice", "avg_score", default=0)),
            "time_spent":   _cmp(_safe_get(this_week, "totals", "total_time_minutes", default=0), _safe_get(last_week, "totals", "total_time_minutes", default=0)),
            "words":        _cmp(_safe_get(this_week, "totals", "total_words", default=0), _safe_get(last_week, "totals", "total_words", default=0)),
            "lessons":      _cmp(_safe_get(this_week, "learning", "lessons_completed", default=0), _safe_get(last_week, "learning", "lessons_completed", default=0)),
        }

    # ── Insights (rule-based) ────────────────────────────────
    insights = []
    if all_errors:
        top_e = max(all_errors, key=lambda e: e.get("frequency", 0))
        insights.append({"type": "warning", "icon": "⚠️", "text": f"{top_e.get('error_type','').capitalize()} errors are most common", "detail": f"'{top_e.get('original_word','')}' appears {top_e.get('frequency',0)} {'time' if top_e.get('frequency',0) == 1 else 'times'}"})
    if len(scored_practice) >= 3:
        recent = [float(p["overall_score"]) for p in scored_practice[-3:]]
        first3  = [float(p["overall_score"]) for p in scored_practice[:3]]
        if sum(recent) / 3 > sum(first3) / 3:
            insights.append({"type": "success", "icon": "💡", "text": "Practice scores are improving!", "detail": f"Avg went from {round(sum(first3)/3,1)} → {round(sum(recent)/3,1)}"})
    streak = profile.get("current_streak", 0)
    if 0 < streak < 7:
        insights.append({"type": "info", "icon": "🔥", "text": f"{streak} day streak! Keep going!", "detail": f"{7-streak} more days to unlock Week Warrior badge"})
    scored_task_types = [t for t in task_type_stats if t["avg_score"] is not None]
    if scored_task_types:
        weakest = min(scored_task_types, key=lambda x: x["avg_score"])
        insights.append({"type": "suggestion", "icon": "🎯", "text": f"Focus on {weakest['type']} writing", "detail": f"Your {weakest['type']} avg is {weakest['avg_score']}/10 (lowest)"})

    # ── Overview cards ───────────────────────────────────────
    def _avg(values: list) -> float:
        nums = [float(v) for v in values if isinstance(v, (int, float))]
        if not nums:
            return 0.0
        return round(sum(nums) / len(nums), 1)

    accuracy = await _calculate_accuracy(user_id)
    avg_practice_score = round(sum(float(p["overall_score"]) for p in scored_practice) / len(scored_practice), 1) if scored_practice else 0.0
    all_time_words = sum(p.get("word_count", 0) for p in all_practice)

    period_accuracy = 0.0
    period_avg_practice_score = 0.0
    period_words = 0
    period_practice_done = 0
    period_errors = 0
    period_errors_resolved = 0
    period_time_minutes = 0
    period_credits = 0

    if period_docs:
        if period == "daily":
            period_accuracy = _avg([_safe_get(d, "totals", "accuracy_percentage", default=0) for d in period_docs])
            period_avg_practice_score = _avg([_safe_get(d, "practice", "average_score", default=0) for d in period_docs])
            period_words = int(sum(_safe_get(d, "totals", "total_words", default=0) for d in period_docs))
            period_practice_done = int(sum(_safe_get(d, "practice", "tasks_completed", default=0) for d in period_docs))
            period_errors = int(sum(_safe_get(d, "errors", "total_made", default=0) for d in period_docs))
            period_errors_resolved = int(sum(_safe_get(d, "errors", "total_fixed", default=0) for d in period_docs))
            period_time_minutes = int(sum(_daily_minutes(d) for d in period_docs))
            period_credits = int(sum(_safe_get(d, "totals", "total_credits", default=0) for d in period_docs))
        elif period == "monthly":
            period_accuracy = _avg([_safe_get(m, "totals", "avg_accuracy", default=0) for m in period_docs])
            period_avg_practice_score = _avg([_safe_get(m, "practice", "avg_score", default=0) for m in period_docs])
            period_words = int(sum(_safe_get(m, "totals", "total_words", default=0) for m in period_docs))
            period_practice_done = int(sum(_safe_get(m, "practice", "tasks_completed", default=0) for m in period_docs))
            period_errors = int(sum(_safe_get(m, "errors", "total_made", default=0) for m in period_docs))
            period_errors_resolved = int(sum(_safe_get(m, "errors", "total_fixed", default=0) for m in period_docs))
            period_time_minutes = int(sum(_safe_get(m, "totals", "total_time_minutes", default=0) for m in period_docs))
            period_credits = int(sum(_safe_get(m, "totals", "total_credits", default=0) for m in period_docs))
        else:
            period_accuracy = _avg([_safe_get(w, "totals", "avg_daily_accuracy", default=0) for w in period_docs])
            period_avg_practice_score = _avg([_safe_get(w, "practice", "avg_score", default=0) for w in period_docs])
            period_words = int(sum(_safe_get(w, "totals", "total_words", default=0) for w in period_docs))
            period_practice_done = int(sum(_safe_get(w, "practice", "tasks_completed", default=0) for w in period_docs))
            period_errors = int(sum(_safe_get(w, "errors", "total_made", default=0) for w in period_docs))
            period_errors_resolved = int(sum(_safe_get(w, "errors", "total_fixed", default=0) for w in period_docs))
            period_time_minutes = int(sum(_safe_get(w, "totals", "total_time_minutes", default=0) for w in period_docs))
            period_credits = int(sum(_safe_get(w, "totals", "total_credits", default=0) for w in period_docs))
    else:
        now = datetime.utcnow()
        if period == "daily":
            since = now - timedelta(days=7)
            period_label = "Last 7 days"
        elif period == "monthly":
            since = now - timedelta(days=180)
            period_label = "Last 6 months"
        else:
            since = now - timedelta(days=56)
            period_label = "Last 8 weeks"

        period_practice = []
        for p in all_practice:
            submitted_at = p.get("submitted_at")
            if isinstance(submitted_at, datetime) and submitted_at >= since:
                period_practice.append(p)

        period_scores = [float(p["overall_score"]) for p in period_practice if _is_scored_practice(p)]
        period_accuracy = round(_avg([s * 10 for s in period_scores]), 1) if period_scores else 0
        period_avg_practice_score = _avg(period_scores)
        period_words = int(sum(p.get("word_count", 0) for p in period_practice))
        period_practice_done = len(period_scores)
        period_errors = int(sum(len((p.get("analysis") or {}).get("errors", []) or []) for p in period_practice))
        period_errors_resolved = int(len([e for e in all_errors if e.get("resolved", False)]))
        period_time_minutes = int(round(total_time))
        period_credits = int(sum(p.get("credits_earned", 0) for p in period_practice))

        if period_practice_done == 0:
            period_accuracy = accuracy
            period_avg_practice_score = avg_practice_score
            period_words = int(all_time_words)
            period_practice_done = len(all_practice)
            period_errors = int(sum(e.get("frequency", 0) for e in all_errors))
            period_errors_resolved = int(len([e for e in all_errors if e.get("resolved", False)]))
            period_time_minutes = int(total_time)
            period_credits = int(profile.get("total_credits", 0))

    return {
        "period": period,
        "overview_cards": {
            "level": profile.get("current_level", 1),
            "accuracy": round(period_accuracy, 1),
            "overall_accuracy": accuracy,
            "streak": profile.get("current_streak", 0),
            "best_streak": profile.get("best_streak", 0),
            "credits": period_credits,
            "total_credits": profile.get("total_credits", 0),
            "rank": profile.get("rank", "Beginner Writer"),
            "total_words": period_words,
            "practice_done": period_practice_done,
            "avg_practice_score": round(period_avg_practice_score, 1),
            "total_errors": period_errors,
            "errors_resolved": period_errors_resolved,
            "time_minutes": period_time_minutes,
            "period_label": period_label
        },
        "accuracy_graph": accuracy_graph,
        "error_analysis": {
            "distribution": error_distribution,
            "top_errors": top_errors,
        },
        "learning_progress": {
            "completed_levels": len(completed),
            "total_levels": 30,
            "beginner":     {"done": beginner_done,     "total": 10},
            "intermediate": {"done": intermediate_done, "total": 10},
            "advanced":     {"done": advanced_done,     "total": 10},
            "quiz_performance": quiz_performance,
            "stats": {
                "lessons_completed": len(completed),
                "quizzes_passed": len([p for p in completed if p.get("quiz_scores")]),
                "assignments_done": len([p for p in completed if p.get("assignment", {}).get("submitted")]),
                "completion_rate": round(len(completed) / 30 * 100, 1)
            }
        },
        "practice_performance": {
            "score_trend": practice_scores_trend,
            "by_task_type": task_type_stats,
            "stats": {
                "total_done": len(all_practice),
                "scored_count": len(scored_practice),
                "unscored_count": unscored_count,
                "best_score": max((float(p["overall_score"]) for p in scored_practice), default=0),
                "worst_score": min((float(p["overall_score"]) for p in scored_practice), default=0),
                "avg_score": avg_practice_score
            }
        },
        "time_activity": {
            "heatmap": heatmap_data,
            "distribution": {
                "learning": round(learning_time / total_time * 100, 1) if total_time > 0 else 0,
                "practice": round(practice_time_sum / total_time * 100, 1) if total_time > 0 else 0,
                "total_minutes": total_time
            },
            "daily_bars": daily_time_bars
        },
        "achievements": {
            "badges_earned": badge_timeline,
            "total_earned": len(all_badges_earned),
            "total_available": len(ALL_BADGE_DEFS),
            "next_badges": next_badges,
            "credits_growth": credits_growth,
            "all_badge_defs": ALL_BADGE_DEFS
        },
        "comparison": comparison,
        "insights": insights,
        "ai_lab_summary": await _compute_ai_lab_summary(db, user_id),
    }



async def _compute_ai_lab_summary(db, user_id: str) -> dict:
    from services.ai_lab_service import load_missions
    missions = load_missions()
    attempts = await db.ai_lab_attempts.find({"user_id": user_id}).sort("updated_at", -1).to_list(length=100)
    runs_count = await db.ai_lab_runs.count_documents({"user_id": user_id})
    patterns_count = await db.ai_lab_patterns.count_documents({"user_id": user_id})
    submitted_by_m = {}
    for a in attempts:
        mid = a.get("mission_id")
        if mid and a.get("status") == "submitted" and mid not in submitted_by_m:
            submitted_by_m[mid] = a
    scores = []
    clean = 0
    for sub in submitted_by_m.values():
        cap = (sub.get("evaluation") or {}).get("learner_capability") or {}
        sc = cap.get("weighted_score_100")
        if isinstance(sc, (int, float)):
            scores.append(float(sc))
        if not bool(cap.get("privacy_needs_review", False)):
            clean += 1
    avg_sc = round(sum(scores) / len(scores), 1) if scores else None
    latest_sc = scores[0] if scores else None
    clean_pct = round(clean / len(submitted_by_m) * 100) if submitted_by_m else None
    return {
        "missions_completed": len(submitted_by_m),
        "missions_total": len(missions),
        "avg_score_100": avg_sc,
        "latest_score_100": latest_sc,
        "total_runs": runs_count,
        "saved_patterns": patterns_count,
        "privacy_clean_rate_pct": clean_pct,
    }

def _practice_trend_graph(records: list) -> list:
    """Fallback: build accuracy graph from scored practice records only."""
    scored = [p for p in records if _is_scored_practice(p)]
    return [
        {"label": f"T{i+1}", "accuracy": round(float(p["overall_score"]) * 10, 1), "practice_avg": round(float(p["overall_score"]) * 10, 1), "lessons": 0}
        for i, p in enumerate(scored[-8:])
    ]


# ─── Settings Update ─────────────────────────────────────────
@router.put("/settings")
async def update_settings(data: UpdateSettingsRequest, user=Depends(get_current_user)):
    db = get_db()

    update_fields = {}
    if data.theme is not None:
        update_fields["settings.theme"] = data.theme
    if data.font_size is not None:
        update_fields["settings.font_size"] = data.font_size
    if data.notifications_enabled is not None:
        update_fields["settings.notifications_enabled"] = data.notifications_enabled
    if data.email_notifications is not None:
        update_fields["settings.email_notifications"] = data.email_notifications
    if data.reminder_time is not None:
        update_fields["settings.reminder_time"] = data.reminder_time
    if data.language is not None:
        update_fields["settings.language"] = data.language

    if update_fields:
        await db.users.update_one(
            {"_id": ObjectId(user["id"])},
            {"$set": update_fields}
        )

    return {"message": "Settings updated!"}


# ─── Export Data ──────────────────────────────────────────────
@router.get("/export")
async def export_data(user=Depends(get_current_user)):
    db = get_db()
    user_id = user["id"]

    # Explicit safe allowlist of user profile fields (never expose active_session_id or password_hash)
    safe_user_fields = (
        "id", "name", "email", "role", "app_role", "cohort_id",
        "age_confirmed_18_plus", "pilot_consent", "pilot_consent_at",
        "is_verified", "profile", "settings", "onboarding", "created_at", "last_login",
    )
    safe_user = {k: user[k] for k in safe_user_fields if k in user}

    learning = await db.learning_progress.find({"user_id": user_id}).to_list(length=None)
    practice = await db.practice_records.find({"user_id": user_id}).to_list(length=None)
    errors = await db.error_patterns.find({"user_id": user_id}).to_list(length=None)
    badges = await db.badges.find({"user_id": user_id}).to_list(length=None)
    projects = await db.projects.find({"user_id": user_id}).to_list(length=None)
    project_ids = [p["_id"] for p in projects if "_id" in p]
    project_id_strs = [str(pid) for pid in project_ids]
    project_versions = (
        await db.project_versions.find(
            {"$or": [{"project_id": {"$in": project_ids}}, {"project_id": {"$in": project_id_strs}}]}
        ).to_list(length=None)
        if project_ids
        else []
    )
    ai_lab_attempts = await db.ai_lab_attempts.find({"user_id": user_id}).to_list(length=None)
    ai_lab_runs = await db.ai_lab_runs.find({"user_id": user_id}).to_list(length=None)
    ai_lab_patterns = await db.ai_lab_patterns.find({"user_id": user_id}).to_list(length=None)
    learning_interests = await db.learning_interests.find({"user_id": user_id}).to_list(length=None)
    chat_conversations = await db.chat_conversations.find({"user_id": user_id}).to_list(length=None)
    chat_messages = await db.chat_messages.find({"user_id": user_id}).to_list(length=None)
    chat_documents = await db.chat_documents.find({"user_id": user_id}).to_list(length=None)
    notifications = await db.notifications.find({"user_id": user_id}).to_list(length=None)
    daily_stats = await db.daily_stats.find({"user_id": user_id}).to_list(length=None)
    weekly_stats = await db.weekly_stats.find({"user_id": user_id}).to_list(length=None)
    monthly_stats = await db.monthly_stats.find({"user_id": user_id}).to_list(length=None)

    def _serialize_val(val):
        if isinstance(val, ObjectId):
            return str(val)
        if isinstance(val, datetime):
            return val.isoformat()
        if isinstance(val, dict):
            return {k: _serialize_val(v) for k, v in val.items()}
        if isinstance(val, list):
            return [_serialize_val(v) for v in val]
        return val

    def serialize(docs):
        return [_serialize_val(doc) for doc in docs]

    return {
        "user": _serialize_val(safe_user),
        "learning_progress": serialize(learning),
        "practice_records": serialize(practice),
        "error_patterns": serialize(errors),
        "badges": serialize(badges),
        "projects": serialize(projects),
        "project_versions": serialize(project_versions),
        "ai_lab_attempts": serialize(ai_lab_attempts),
        "ai_lab_runs": serialize(ai_lab_runs),
        "ai_lab_patterns": serialize(ai_lab_patterns),
        "learning_interests": serialize(learning_interests),
        "chat_conversations": serialize(chat_conversations),
        "chat_messages": serialize(chat_messages),
        "chat_documents": serialize(chat_documents),
        "notifications": serialize(notifications),
        "daily_stats": serialize(daily_stats),
        "weekly_stats": serialize(weekly_stats),
        "monthly_stats": serialize(monthly_stats),
        "exported_at": datetime.utcnow().isoformat()
    }
