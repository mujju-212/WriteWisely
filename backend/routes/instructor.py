from __future__ import annotations
import hashlib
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


import csv
import html
import re
import io
import math
import os
import secrets
import statistics
from datetime import datetime, timedelta
from typing import List, Optional

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from fastapi.responses import StreamingResponse

from config import DRAFT_RETENTION_DAYS, PILOT_MAX_SEATS_PER_COHORT, get_db
from middleware.auth_middleware import ensure_cohort_access, require_instructor
from models.schemas import InstructorOverrideRequest
from models.user import UserProfile, UserSettings
from config import hash_password
from services.email_service import (
    generate_otp,
    save_otp,
    send_pilot_nudge_email,
    send_pilot_welcome_email,
)
from services.placement_evaluator import RUBRIC_DIMENSIONS, RUBRIC_VERSION

router = APIRouter()

# Calibration anchor samples for instructor rubric alignment (before marking a cohort)
CALIBRATION_SAMPLES = [
    {
        "band": "Job-Ready (8.7 / 10)",
        "task_id": "PL1_A",
        "task_title": "Baseline (Unaided): Status Update — Missing Port Shipment Data",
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
        "task_title": "Baseline (Unaided): Status Update — Missing Port Shipment Data",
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
        "task_title": "Baseline (Unaided): Status Update — Missing Port Shipment Data",
        "rubric_version": RUBRIC_VERSION,
        "sample_text": (
            "Hi, there is a data issue today in the staging table and some shipments are missing. "
            "The team is looking into it and we will resolve before evening. Please bear with us."
        ),
        "rubric_scores": {"purpose": 4.5, "accuracy": 3.5, "clarity": 4.0, "tone": 4.5, "next_action": 2.5},
        "overall_score": 3.8,
        "rater_notes": "Missing affected ports, owner, verification time, and concrete next update time; promises resolution 'before evening' without evidence.",
    },
    {
        "band": "Job-Ready (8.6 / 10)",
        "task_id": "PL1_B",
        "task_title": "Unseen Transfer (Unaided): Status Update — Duplicate Carrier Feed",
        "rubric_version": RUBRIC_VERSION,
        "sample_text": (
            "Hi Kavita, ahead of today's 5:00 PM weekly distribution, we detected a duplicate carrier feed in today's "
            "batch. Confirmed: the duplicate file landed in the raw ingestion folder. Possible impact: shipment counts "
            "on the executive dashboard may be inflated, though deduplication status is not yet confirmed. Priya is "
            "auditing the raw batch logs with Operations and will report back by 3:30 PM. I will send a go/no-go "
            "distribution update at 3:45 PM."
        ),
        "rubric_scores": {"purpose": 8.5, "accuracy": 9.0, "clarity": 8.5, "tone": 8.5, "next_action": 8.5},
        "overall_score": 8.6,
        "rater_notes": "Clearly separates confirmed facts from possible impact, names Priya and 3:30 PM Operations check, and commits to a 3:45 PM go/no-go update.",
    },
    {
        "band": "Needs Coaching (4.0 / 10)",
        "task_id": "PL1_B",
        "task_title": "Unseen Transfer (Unaided): Status Update — Duplicate Carrier Feed",
        "rubric_version": RUBRIC_VERSION,
        "sample_text": (
            "Hi, today's executive dashboard numbers are wrong because of duplicate data. Operations is fixing it "
            "and we will send the report after 5 PM once ready."
        ),
        "rubric_scores": {"purpose": 4.5, "accuracy": 3.5, "clarity": 4.0, "tone": 4.5, "next_action": 3.5},
        "overall_score": 4.0,
        "rater_notes": "Conflates possible impact with confirmed fact, omits Priya and 3:30 PM deadline, and unilaterally delays the 5:00 PM distribution.",
    },
    {
        "band": "Job-Ready (8.6 / 10)",
        "task_id": "PL2",
        "task_title": "Practice (Hints-Only): Bug Handover Brief",
        "rubric_version": RUBRIC_VERSION,
        "sample_text": (
            "Hi Karthik, end-of-shift handover for the checkout bug: the checkout API returns HTTP 500 whenever a "
            "coupon code includes trailing whitespace, causing ~12 failed orders over the past hour. Current "
            "mitigation: Frontend already deployed a temporary client-side trim workaround so active checkout "
            "traffic is stabilized. Next step for your shift: please add server-side input normalization plus a "
            "regression test and ship by 11:00 AM tomorrow. Logs and payload samples are attached to ticket CHK-204."
        ),
        "rubric_scores": {"purpose": 9.0, "accuracy": 8.5, "clarity": 8.5, "tone": 8.5, "next_action": 8.5},
        "overall_score": 8.6,
        "rater_notes": "Crisp impact (~12 failed orders, HTTP 500 on trailing whitespace), notes frontend trim mitigation, and gives Karthik exact deliverable + 11:00 AM deadline.",
    },
    {
        "band": "Needs Coaching (4.0 / 10)",
        "task_id": "PL2",
        "task_title": "Practice (Hints-Only): Bug Handover Brief",
        "rubric_version": RUBRIC_VERSION,
        "sample_text": (
            "Hi Karthik, checkout is throwing 500 errors on some coupon codes. Frontend tried a quick fix. "
            "Please check the backend code tomorrow morning and fix it."
        ),
        "rubric_scores": {"purpose": 4.5, "accuracy": 3.5, "clarity": 4.0, "tone": 4.5, "next_action": 3.5},
        "overall_score": 4.0,
        "rater_notes": "Omits trailing whitespace root trigger, ~12 failed orders impact, regression test requirement, and the 11:00 AM deadline.",
    },
    {
        "band": "Job-Ready (8.5 / 10)",
        "task_id": "PL3",
        "task_title": "Practice (Hints-Only): Production Incident Escalation",
        "rubric_version": RUBRIC_VERSION,
        "sample_text": (
            "Hi Ritu, escalating a signup OTP latency issue: since 10:15 AM, 20% of new signup OTP emails are "
            "delayed by over 90 seconds. Root cause is not yet confirmed; Ananya has opened a P1 ticket with our "
            "email provider and is tracking their response. Decision needed by 1:00 PM: please approve failing over "
            "to the secondary SMTP relay if latency has not recovered by then. I will send a status check at 12:30 PM."
        ),
        "rubric_scores": {"purpose": 8.5, "accuracy": 9.0, "clarity": 8.5, "tone": 8.5, "next_action": 8.0},
        "overall_score": 8.5,
        "rater_notes": "Calm, factual escalation: states 10:15 AM start, 20% >90s impact, Ananya's P1 vendor ticket, and explicit 1:00 PM approval decision.",
    },
    {
        "band": "Needs Coaching (3.9 / 10)",
        "task_id": "PL3",
        "task_title": "Practice (Hints-Only): Production Incident Escalation",
        "rubric_version": RUBRIC_VERSION,
        "sample_text": (
            "Urgent! OTP emails are super slow right now and users cannot sign up. The email vendor is down. "
            "Should we switch to another SMTP server?"
        ),
        "rubric_scores": {"purpose": 4.5, "accuracy": 3.0, "clarity": 4.0, "tone": 4.0, "next_action": 4.0},
        "overall_score": 3.9,
        "rater_notes": "Alarmist tone, invents 'vendor is down', omits 20%/90s metrics, Ananya's P1 ticket, and the 1:00 PM decision deadline.",
    },
    {
        "band": "Job-Ready (8.6 / 10)",
        "task_id": "PL4",
        "task_title": "Practice (Hints-Only): Sprint Review Follow-up & Action Items",
        "rubric_version": RUBRIC_VERSION,
        "sample_text": (
            "Hi team, thanks for a productive Sprint 13 review. Key decision: mobile CSV export is deferred to "
            "Sprint 14 so we protect core release stability. Action items: (1) Meera — complete API pagination "
            "tests by Wednesday 5:00 PM; (2) Deepak — share updated Figma specs by Thursday 12:00 PM. "
            "Please reply with any corrections or missed blockers by EOD today so our Sprint 14 board stays accurate."
        ),
        "rubric_scores": {"purpose": 8.5, "accuracy": 9.0, "clarity": 9.0, "tone": 8.5, "next_action": 8.0},
        "overall_score": 8.6,
        "rater_notes": "Captures the exact deferral decision, both named owners with deadlines, and invites corrections by EOD today.",
    },
    {
        "band": "Needs Coaching (4.1 / 10)",
        "task_id": "PL4",
        "task_title": "Practice (Hints-Only): Sprint Review Follow-up & Action Items",
        "rubric_version": RUBRIC_VERSION,
        "sample_text": (
            "Hi all, good meeting today. We decided to move some mobile work to next sprint. Meera and Deepak "
            "will finish their testing and design tasks this week. Let me know if anything is missing."
        ),
        "rubric_scores": {"purpose": 4.5, "accuracy": 4.0, "clarity": 4.0, "tone": 4.5, "next_action": 3.5},
        "overall_score": 4.1,
        "rater_notes": "Vague feature name, missing exact Wed 5:00 PM / Thu 12:00 PM deadlines, and no EOD correction cutoff.",
    },
    {
        "band": "Job-Ready (8.7 / 10)",
        "task_id": "PL5",
        "task_title": "Practice (Hints-Only): Request for Clarification on Ambiguous Spec",
        "rubric_version": RUBRIC_VERSION,
        "sample_text": (
            "Hi Neha, before we begin backend work on Ticket #418 ('Archive inactive users'), could you confirm "
            "two spec details by 3:00 PM today? (1) Should the inactivity threshold be 30 days or 90 days? "
            "(2) When an account is archived, should login be blocked or should it auto-reactivate on sign-in? "
            "Backend implementation is ready to start immediately once you confirm these two behaviors."
        ),
        "rubric_scores": {"purpose": 9.0, "accuracy": 9.0, "clarity": 8.5, "tone": 8.5, "next_action": 8.5},
        "overall_score": 8.7,
        "rater_notes": "References Ticket #418, asks crisp numbered binary questions, links directly to dev readiness, and gives a 3:00 PM cutoff.",
    },
    {
        "band": "Needs Coaching (4.2 / 10)",
        "task_id": "PL5",
        "task_title": "Practice (Hints-Only): Request for Clarification on Ambiguous Spec",
        "rubric_version": RUBRIC_VERSION,
        "sample_text": (
            "Hi, Ticket 418 is unclear and we have doubts about inactive users and login behavior. "
            "Please update the ticket soon so backend can start."
        ),
        "rubric_scores": {"purpose": 4.5, "accuracy": 4.0, "clarity": 4.0, "tone": 4.5, "next_action": 4.0},
        "overall_score": 4.2,
        "rater_notes": "Does not list the 30 vs 90 day or block vs auto-reactivate choices, and omits the 3:00 PM today deadline.",
    },
    {
        "band": "Job-Ready (8.6 / 10)",
        "task_id": "PL6",
        "task_title": "Practice (Hints-Only): Client Delay Notice & Recovery Plan",
        "rubric_version": RUBRIC_VERSION,
        "sample_text": (
            "Dear Ms. Nair, I am writing to share a 24-hour schedule adjustment for UAT delivery: we will now "
            "deliver the UAT environment on Friday at 5:00 PM instead of Thursday at 5:00 PM due to a third-party "
            "SSO certificate validation issue. Importantly, next Wednesday's production go-live date remains "
            "unchanged. Our security team is completing the renewed certificate handshake today, and I would be "
            "glad to host a 10-minute UAT walkthrough on Friday at 5:15 PM. Please let me know if that time works."
        ),
        "rubric_scores": {"purpose": 8.5, "accuracy": 9.0, "clarity": 8.5, "tone": 9.0, "next_action": 8.0},
        "overall_score": 8.6,
        "rater_notes": "Professional client tone, clear Thu->Fri 5:00 PM shift + SSO cause, reassures Wednesday go-live, and offers Friday 5:15 PM walkthrough.",
    },
    {
        "band": "Needs Coaching (4.0 / 10)",
        "task_id": "PL6",
        "task_title": "Practice (Hints-Only): Client Delay Notice & Recovery Plan",
        "rubric_version": RUBRIC_VERSION,
        "sample_text": (
            "Hi Ms. Nair, sorry to inform you that UAT will be delayed by one day because of a certificate error. "
            "We are working hard to fix it and will share access once ready."
        ),
        "rubric_scores": {"purpose": 4.5, "accuracy": 4.0, "clarity": 4.0, "tone": 4.0, "next_action": 3.5},
        "overall_score": 4.0,
        "rater_notes": "Omits revised Friday 5:00 PM time, fails to reassure Wednesday go-live is safe, and omits the Friday 5:15 PM walkthrough offer.",
    },
    {
        "band": "Job-Ready (8.7 / 10)",
        "task_id": "PL7_A",
        "task_title": "Unaided Baseline #2 — Payment Gateway Webhook Timeout",
        "rubric_version": RUBRIC_VERSION,
        "sample_text": (
            "Hi Deepa, heads-up ahead of your 12:30 PM client demo: since 11:20 AM IST, Razorpay webhook callbacks "
            "on our Mumbai (ap-south-1) cluster have been timing out after 5 seconds, leaving 38 paid UPI orders in "
            "'Pending Confirmation'. Confirmed: no customers have been double-charged. Unknown: root cause and fix "
            "ETA are not yet confirmed. Ananya (Payments SRE) is auditing the Redis queue consumer and will report "
            "findings by 12:00 PM IST. I will send you a concise status update at 12:15 PM IST."
        ),
        "rubric_scores": {"purpose": 9.0, "accuracy": 9.0, "clarity": 8.5, "tone": 8.5, "next_action": 8.5},
        "overall_score": 8.7,
        "rater_notes": "Exact 38 UPI orders / 11:20 AM scope, confirms zero double-charges, names Ananya + 12:00 PM check, avoids inventing ETA, and sets 12:15 PM update.",
    },
    {
        "band": "Needs Coaching (3.9 / 10)",
        "task_id": "PL7_A",
        "task_title": "Unaided Baseline #2 — Payment Gateway Webhook Timeout",
        "rubric_version": RUBRIC_VERSION,
        "sample_text": (
            "Hi Deepa, Razorpay payments are failing right now on Mumbai servers and many UPI orders are stuck. "
            "SRE is checking Redis and it should be fixed in 30 minutes."
        ),
        "rubric_scores": {"purpose": 4.5, "accuracy": 3.0, "clarity": 4.0, "tone": 4.5, "next_action": 3.5},
        "overall_score": 3.9,
        "rater_notes": "Invents an unverified 30-minute ETA, omits exact 38-order count and no-double-charge confirmation, and gives no owner or update time.",
    },
    {
        "band": "Job-Ready (8.6 / 10)",
        "task_id": "PL7_B",
        "task_title": "Unaided Transfer #2 — Auth Token Expiry Spike",
        "rubric_version": RUBRIC_VERSION,
        "sample_text": (
            "Hi Karthik, sharing a status update ahead of your 3:30 PM IST leadership sync: after our 2:00 PM IST "
            "mobile release (v4.8.1), ~120 active Android 13 sessions began hitting premature 15-minute JWT refresh "
            "logouts. Confirmed: iOS and Web are unaffected. Pending: no rollback decision or fix ETA has been made "
            "yet. Sneha (Auth Backend) is inspecting the token-signing key rotation logs and will share findings by "
            "3:00 PM IST. I will send a go/no-go rollback recommendation by 3:15 PM IST."
        ),
        "rubric_scores": {"purpose": 9.0, "accuracy": 8.5, "clarity": 8.5, "tone": 8.5, "next_action": 8.5},
        "overall_score": 8.6,
        "rater_notes": "Isolates ~120 Android 13 v4.8.1 sessions vs unaffected iOS/Web, names Sneha + 3:00 PM findings, avoids premature rollback claim, and commits to 3:15 PM go/no-go.",
    },
    {
        "band": "Needs Coaching (4.0 / 10)",
        "task_id": "PL7_B",
        "task_title": "Unaided Transfer #2 — Auth Token Expiry Spike",
        "rubric_version": RUBRIC_VERSION,
        "sample_text": (
            "Hi Karthik, users are getting logged out after today's mobile release due to a JWT bug. "
            "Auth team is rolling it back soon before your sync."
        ),
        "rubric_scores": {"purpose": 4.5, "accuracy": 3.0, "clarity": 4.0, "tone": 4.5, "next_action": 4.0},
        "overall_score": 4.0,
        "rater_notes": "Falsely claims a rollback is underway, omits Android 13 / ~120 sessions scope and iOS/Web safety, and omits Sneha + 3:00 PM / 3:15 PM timestamps.",
    },
]

LLM_INPUT_COST_USD_PER_1M = float(os.getenv("LLM_INPUT_COST_USD_PER_1M", "0.25"))
LLM_OUTPUT_COST_USD_PER_1M = float(os.getenv("LLM_OUTPUT_COST_USD_PER_1M", "1.50"))
USD_TO_INR_RATE = float(os.getenv("USD_TO_INR_RATE", "90.0"))


def _csv_safe(value):
    if isinstance(value, str) and value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _csv_safe_row(row):
    return [_csv_safe(cell) for cell in row]


def _safe_filename_segment(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", str(value or "cohort")).strip("._")
    return cleaned[:64] or "cohort"


def _blind_alias_map(user_ids: list[str]) -> dict[str, str]:
    return {uid: f"Learner #{i:02d}" for i, uid in enumerate(sorted(set(user_ids)), start=1)}



CANONICAL_TASK_PAIRS: dict[str, tuple[str, str]] = {
    "PL1_A": ("status_update_01", "baseline_a"),
    "PL1_B": ("status_update_01", "transfer_b"),
    "PL7_A": ("escalation_02", "baseline_a"),
    "PL7_B": ("escalation_02", "transfer_b"),
}


def _resolve_pair_info(rec: dict) -> tuple[Optional[str], Optional[str]]:
    """Return canonical (pair_id, pair_role) for a placement record, or (None, None) if unpaired."""
    tid = rec.get("task_id")
    if tid in CANONICAL_TASK_PAIRS:
        return CANONICAL_TASK_PAIRS[tid]
    pid = rec.get("pair_id")
    prole = rec.get("pair_role")
    if pid and prole in {"baseline_a", "transfer_b"}:
        return str(pid), str(prole)
    return None, None


def _practice_band_label(score: Optional[float]) -> str:
    """Honest writing-practice band label (never claims validated 'job-ready' hiring status)."""
    if score is None:
        return "Not Yet Scored"
    if score >= 8.0:
        return "Strong (Practice Band)"
    if score >= 6.0:
        return "Developing (Practice Band)"
    return "Needs Coaching (Practice Band)"


def _record_timestamp(rec: dict) -> datetime:
    ts = rec.get("submitted_at") or rec.get("created_at")
    if isinstance(ts, datetime):
        return ts
    if isinstance(ts, str):
        try:
            return datetime.fromisoformat(ts.replace("Z", "+00:00")).replace(tzinfo=None)
        except Exception:
            pass
    return datetime.min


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


def _is_originality_flagged(tel: Optional[dict]) -> bool:
    if not isinstance(tel, dict):
        return False
    return (tel.get("typed_ratio_pct", 100.0) < 70.0) or (tel.get("large_paste_count", 0) >= 1)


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
            {
                "user_id": {"$in": learner_ids},
                "track": {"$ne": "ai_communication_lab"},
                "$or": [
                    {"cohort_id": scoped_cohort},
                    {"cohort_id": {"$exists": False}},
                    {"cohort_id": None},
                ],
            }
        ).sort("submitted_at", -1).to_list(length=5000)

    starters = {r["user_id"] for r in records}
    rec_by_id = {str(r["_id"]): r for r in records if r.get("_id") is not None}
    completed_loops_by_user: dict[str, set[str]] = {}
    unscored_count = 0
    baseline_scores = []
    transfer_scores = []
    scored_all = []

    chrono_records = sorted(records, key=_record_timestamp)
    first_baseline_seen: dict[tuple[str, str], datetime] = {}
    first_baseline: dict[tuple[str, str], tuple[float, datetime]] = {}
    first_transfer_seen: dict[tuple[str, str], datetime] = {}
    first_transfer: dict[tuple[str, str], tuple[float, datetime]] = {}
    reversed_order_excluded = 0

    for r in chrono_records:
        uid = r["user_id"]
        tid = r.get("task_id") or ""

        parent_id = r.get("parent_submission_id")
        if parent_id and str(parent_id) in rec_by_id and str(parent_id) != str(r.get("_id")):
            parent_rec = rec_by_id[str(parent_id)]
            if parent_rec.get("user_id") == uid and (not tid or parent_rec.get("task_id") == tid):
                completed_loops_by_user.setdefault(uid, set()).add(tid or str(parent_id))

        pair_id, pair_role = _resolve_pair_info(r)
        ts = _record_timestamp(r)
        is_first_baseline_attempt = False
        is_first_transfer_attempt = False
        if pair_id and pair_role == "baseline_a":
            key = (uid, pair_id)
            if key not in first_baseline_seen:
                first_baseline_seen[key] = ts
                is_first_baseline_attempt = True
        elif pair_id and pair_role == "transfer_b":
            key = (uid, pair_id)
            if key in first_baseline_seen and ts >= first_baseline_seen[key]:
                if key not in first_transfer_seen:
                    first_transfer_seen[key] = ts
                    is_first_transfer_attempt = True
            else:
                reversed_order_excluded += 1

        if not _is_scored(r):
            unscored_count += 1
            continue

        eff = _effective_score(r)
        if eff is None:
            continue
        scored_all.append(eff)

        if pair_role == "baseline_a":
            baseline_scores.append(eff)
            if pair_id and is_first_baseline_attempt:
                first_baseline[(uid, pair_id)] = (eff, ts)
        elif pair_role == "transfer_b":
            transfer_scores.append(eff)
            if pair_id and is_first_transfer_attempt and (uid, pair_id) in first_baseline:
                first_transfer[(uid, pair_id)] = (eff, ts)

    enrolled = len(learner_ids)
    starters_pct = round((len(starters) / enrolled * 100), 1) if enrolled else 0.0
    two_loop_completers = sum(1 for tasks in completed_loops_by_user.values() if len(tasks) >= 2)
    one_loop_completers = sum(1 for tasks in completed_loops_by_user.values() if len(tasks) >= 1)
    revision_pct = round((two_loop_completers / len(starters) * 100), 1) if starters else 0.0

    matched_keys = sorted(set(first_baseline) & set(first_transfer))
    paired_count = len(matched_keys)
    paired_unique_learners = len({k[0] for k in matched_keys})
    baseline_started_pairs = len(first_baseline)
    baseline_only_dropout_count = max(0, baseline_started_pairs - paired_count)
    pair_completion_rate_pct = (
        round((paired_count / baseline_started_pairs) * 100, 1) if baseline_started_pairs else 0.0
    )

    pair_breakdown: dict[str, dict] = {}
    if paired_count:
        paired_b_vals = [first_baseline[k][0] for k in matched_keys]
        paired_t_vals = [first_transfer[k][0] for k in matched_keys]
        deltas = [round(t - b, 4) for b, t in zip(paired_b_vals, paired_t_vals)]
        paired_baseline_avg = round(sum(paired_b_vals) / paired_count, 2)
        paired_transfer_avg = round(sum(paired_t_vals) / paired_count, 2)
        paired_uplift_delta = round(sum(deltas) / paired_count, 2)
        paired_uplift_median = round(float(statistics.median(deltas)), 2)

        for pid in sorted({k[1] for k in set(first_baseline) | set(first_transfer)}):
            p_keys = [k for k in matched_keys if k[1] == pid]
            p_started = sum(1 for k in first_baseline if k[1] == pid)
            if p_keys:
                pb = [first_baseline[k][0] for k in p_keys]
                pt = [first_transfer[k][0] for k in p_keys]
                pd = [round(t - b, 4) for b, t in zip(pb, pt)]
                pair_breakdown[pid] = {
                    "paired_count": len(p_keys),
                    "baseline_started": p_started,
                    "dropout_count": max(0, p_started - len(p_keys)),
                    "baseline_avg": round(sum(pb) / len(p_keys), 2),
                    "transfer_avg": round(sum(pt) / len(p_keys), 2),
                    "mean_delta": round(sum(pd) / len(p_keys), 2),
                    "median_delta": round(float(statistics.median(pd)), 2),
                }
            else:
                pair_breakdown[pid] = {
                    "paired_count": 0,
                    "baseline_started": p_started,
                    "dropout_count": p_started,
                    "baseline_avg": None,
                    "transfer_avg": None,
                    "mean_delta": None,
                    "median_delta": None,
                }
    else:
        paired_baseline_avg = None
        paired_transfer_avg = None
        paired_uplift_delta = None
        paired_uplift_median = None

    cost_telemetry = _compute_cost_telemetry(records)
    inv_total = await db.provider_invocations.count_documents({"cohort_id": scoped_cohort})
    inv_unscored = await db.provider_invocations.count_documents(
        {"cohort_id": scoped_cohort, "status": {"$in": ["unscored", "error", "reserved"]}}
    )
    cost_telemetry["provider_invocations_total"] = inv_total
    cost_telemetry["provider_invocations_unscored"] = inv_unscored
    cost_telemetry["is_estimated"] = True

    cohort_settings = await db.cohort_settings.find_one({"cohort_id": scoped_cohort}) or {}

    return {
        "cohort_id": scoped_cohort,
        "enrolled_learners": enrolled,
        "active_starters": len(starters),
        "starters_pct": starters_pct,
        "revision_loop_completers": two_loop_completers,
        "one_loop_completers": one_loop_completers,
        "revision_completion_pct": revision_pct,
        "total_submissions": len(records),
        "scored_submissions": len(scored_all),
        "unscored_queue_count": unscored_count,
        "avg_scored_overall": round(sum(scored_all) / len(scored_all), 2) if scored_all else None,
        "baseline_unaided_avg": round(sum(baseline_scores) / len(baseline_scores), 2) if baseline_scores else None,
        "transfer_unaided_avg": round(sum(transfer_scores) / len(transfer_scores), 2) if transfer_scores else None,
        "paired_learners_count": paired_count,
        "paired_unique_learners": paired_unique_learners,
        "paired_baseline_avg": paired_baseline_avg,
        "paired_transfer_avg": paired_transfer_avg,
        "paired_uplift_delta": paired_uplift_delta,
        "paired_uplift_median": paired_uplift_median,
        "baseline_started_pairs": baseline_started_pairs,
        "baseline_only_dropout_count": baseline_only_dropout_count,
        "pair_completion_rate_pct": pair_completion_rate_pct,
        "reversed_order_excluded": reversed_order_excluded,
        "pair_breakdown": pair_breakdown,
        "transfer_release": {
            "release_all_transfers": bool(cohort_settings.get("release_all_transfers", False)),
            "released_transfer_tasks": cohort_settings.get("released_transfer_tasks") or [],
            "released_at": cohort_settings["released_at"].isoformat() if hasattr(cohort_settings.get("released_at"), "isoformat") else None,
        },
        "cost_telemetry": cost_telemetry,
        "retention_policy_days": DRAFT_RETENTION_DAYS,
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
        {"_id": 1, "name": 1, "email": 1, "last_login": 1, "invite_status": 1, "invite_last_sent_at": 1, "provisioned_by_instructor": 1},
    ).to_list(length=500)

    learner_ids = [str(u["_id"]) for u in learners]
    records = []
    if learner_ids:
        records = await db.practice_records.find(
            {"user_id": {"$in": learner_ids}, "track": {"$ne": "ai_communication_lab"}}
        ).sort("submitted_at", -1).to_list(length=5000)

    by_user = {uid: [] for uid in learner_ids}
    for r in records:
        if r["user_id"] in by_user:
            by_user[r["user_id"]].append(r)

    progress_by_user: dict[str, list[dict]] = {uid: [] for uid in learner_ids}
    if learner_ids:
        prog_docs = await db.learning_progress.find(
            {"user_id": {"$in": learner_ids}},
            {"user_id": 1, "level_number": 1, "quiz_scores": 1},
        ).to_list(length=5000)
        for p in prog_docs:
            uid_p = p.get("user_id")
            if uid_p in progress_by_user:
                progress_by_user[uid_p].append(p)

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
        flagged_orig = 0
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
            flagged_orig = sum(1 for r in u_recs if _is_originality_flagged(r.get("originality_telemetry")))
            if flagged_orig:
                flags.append(f"Originality signal ({flagged_orig} flagged)")
                priority = min(priority, 2)

        # Stuck learner detection: >=3 consecutive scored practice < 6.0 OR >=3 quiz attempts < 60%
        consec_low_practice = 0
        max_consec_low_practice = 0
        for r in scored:
            eff = _effective_score(r)
            if eff is not None and eff < 6.0:
                consec_low_practice += 1
                max_consec_low_practice = max(max_consec_low_practice, consec_low_practice)
            else:
                consec_low_practice = 0

        low_quiz_count = 0
        for p in progress_by_user.get(uid, []):
            for q in p.get("quiz_scores", []) or []:
                total_q = q.get("total", 0)
                if total_q > 0 and (q.get("score", 0) / total_q) < 0.60:
                    low_quiz_count += 1

        if max_consec_low_practice >= 3 or low_quiz_count >= 3:
            flags.append("Stuck (3+ low attempts)")
            priority = min(priority, 1)

        inv_status = u.get("invite_status")
        if inv_status == "failed" and not u.get("last_login"):
            flags.insert(0, "Welcome email failed — resend setup code")
            priority = min(priority, 1)

        interventions.append({
            "learner_id": uid,
            "name": u.get("name", "Learner"),
            "email": u.get("email", ""),
            "total_submissions": len(u_recs),
            "revision_count": len(revisions),
            "unscored_count": len(unscored),
            "avg_score": avg_score,
            "practice_band": _practice_band_label(avg_score),
            "flags": flags or ["On track"],
            "needs_attention": len(flags) > 0,
            "priority": priority,
            "originality_flagged_count": flagged_orig,
            "provisioned_by_instructor": bool(u.get("provisioned_by_instructor", False)),
            "invite_status": inv_status,
            "invite_last_sent_at": (
                u["invite_last_sent_at"].isoformat()
                if hasattr(u.get("invite_last_sent_at"), "isoformat")
                else None
            ),
            "has_logged_in": u.get("last_login") is not None,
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

    query = {"user_id": {"$in": learner_ids}, "track": {"$ne": "ai_communication_lab"}}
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
            or (d.get("analysis") or {}).get("category_scores", {}),
            "rubric_version": d.get("rubric_version", RUBRIC_VERSION),
            "model_name": d.get("model_name"),
            "provider": d.get("provider"),
            "evaluation_error": d.get("evaluation_error"),
            "originality_telemetry": d.get("originality_telemetry"),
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
    learner = None
    if ObjectId.is_valid(str(record.get("user_id") or "")):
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
async def get_calibration_samples(
    task_id: Optional[str] = Query(default=None),
    user=Depends(require_instructor),
):
    """Return benchmark anchor scripts across proficiency bands for instructor calibration."""
    filtered = CALIBRATION_SAMPLES
    if task_id and task_id.strip():
        target = task_id.strip().upper()
        filtered = [s for s in CALIBRATION_SAMPLES if s.get("task_id", "").upper() == target]
    return {
        "rubric_version": RUBRIC_VERSION,
        "dimensions": list(RUBRIC_DIMENSIONS),
        "task_id_filter": task_id.strip().upper() if task_id and task_id.strip() else None,
        "samples": filtered,
    }


@router.get("/export.csv")
async def export_cohort_csv(
    cohort_id: Optional[str] = Query(default=None),
    blind: bool = Query(default=False, description="When true, mask learner names/emails into pseudonymous aliases"),
    minimal: bool = Query(default=False, description="When true, emit minimal external report with zero IDs, comments, trainer identity, or raw telemetry"),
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
            {"user_id": {"$in": learner_ids}, "track": {"$ne": "ai_communication_lab"}}
        ).sort("submitted_at", -1).to_list(length=5000)

    alias_map = _blind_alias_map([d["user_id"] for d in docs]) if blind else {}

    buf = io.StringIO()
    writer = csv.writer(buf)
    if minimal:
        writer.writerow([
            "cohort_id",
            "pair_id",
            "task_id",
            "task_mode",
            "attempt_stage",
            "review_status",
            "rubric_version",
            "overall_score",
            "purpose",
            "accuracy",
            "clarity",
            "tone",
            "next_action",
            "practice_band",
            "submitted_date",
        ])
        for d in docs:
            scored = _is_scored(d)
            eff = _effective_score(d)
            ov = d.get("instructor_override") if isinstance(d.get("instructor_override"), dict) else {}
            rubric = (
                ov.get("rubric_scores")
                or d.get("rubric_scores")
                or (d.get("analysis") or {}).get("category_scores", {})
            ) if scored else {}
            pair_id, _ = _resolve_pair_info(d)
            sub_date = d["submitted_at"].strftime("%Y-%m-%d") if hasattr(d.get("submitted_at"), "isoformat") else ""
            writer.writerow(_csv_safe_row([
                scoped_cohort,
                pair_id or "",
                d.get("task_id", ""),
                d.get("task_mode") or d.get("mode", ""),
                d.get("attempt_stage", "draft"),
                d.get("review_status", "scored" if scored else "unscored"),
                d.get("rubric_version", RUBRIC_VERSION),
                eff if eff is not None else "",
                rubric.get("purpose", ""),
                rubric.get("accuracy", ""),
                rubric.get("clarity", ""),
                rubric.get("tone", ""),
                rubric.get("next_action", ""),
                _practice_band_label(eff),
                sub_date,
            ]))
        buf.seek(0)
        filename = f"writewisely-cohort-{_safe_filename_segment(scoped_cohort)}-external-minimal.csv"
    else:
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
            "orig_typed_ratio_pct",
            "orig_active_typing_seconds",
            "orig_paste_count",
            "orig_large_paste_count",
            "orig_pasted_chars",
            "orig_typed_chars",
            "orig_tab_blur_count",
            "orig_flagged",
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
                or (d.get("analysis") or {}).get("category_scores", {})
            ) if scored else {}

            writer.writerow(_csv_safe_row([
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
                (d.get("originality_telemetry") or {}).get("typed_ratio_pct", ""),
                (d.get("originality_telemetry") or {}).get("active_typing_seconds", ""),
                (d.get("originality_telemetry") or {}).get("paste_count", ""),
                (d.get("originality_telemetry") or {}).get("large_paste_count", ""),
                (d.get("originality_telemetry") or {}).get("pasted_chars", ""),
                (d.get("originality_telemetry") or {}).get("typed_chars", ""),
                (d.get("originality_telemetry") or {}).get("tab_blur_count", ""),
                (
                    "yes"
                    if _is_originality_flagged(d.get("originality_telemetry"))
                    else "no"
                )
                if d.get("originality_telemetry")
                else "",
            ]))

        buf.seek(0)
        filename = f"writewisely-cohort-{_safe_filename_segment(scoped_cohort)}{'-pseudonymous' if blind else ''}.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class RosterLearnerItem(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    email: str = Field(..., min_length=3, max_length=200)


class RosterImportRequest(BaseModel):
    cohort_id: Optional[str] = None
    learners: List[RosterLearnerItem] = Field(default_factory=list)
    csv_text: Optional[str] = None


class NudgeLearnerRequest(BaseModel):
    cohort_id: Optional[str] = None
    message: Optional[str] = Field(default=None, max_length=400)
    send_email: bool = False


@router.post("/roster/import")
async def import_cohort_roster(
    payload: RosterImportRequest,
    user=Depends(require_instructor),
):
    """Bulk-import learners (JSON list or CSV text) into an instructor's cohort with seat-cap enforcement."""
    db = get_db()
    scoped_cohort = ensure_cohort_access(user, payload.cohort_id)

    candidates: list[tuple[str, str]] = []
    for item in payload.learners:
        candidates.append((item.name.strip(), item.email.strip().lower()))

    if payload.csv_text and payload.csv_text.strip():
        reader = csv.reader(io.StringIO(payload.csv_text.strip()))
        for idx, row in enumerate(reader):
            if not row or len(row) < 2:
                continue
            c0, c1 = row[0].strip(), row[1].strip()
            # Skip header row
            if idx == 0 and ("email" in c0.lower() or "email" in c1.lower()):
                continue
            if "@" in c0 and "@" not in c1:
                email, name = c0.lower(), c1
            else:
                name, email = c0, c1.lower()
            if name and "@" in email:
                candidates.append((name, email))

    if not candidates:
        raise HTTPException(status_code=400, detail="Provide at least one learner via learners[] or csv_text (name,email).")

    # Deduplicate within the incoming payload
    seen_payload: set[str] = set()
    unique_candidates: list[tuple[str, str]] = []
    skipped: list[dict] = []
    for name, email in candidates:
        if "@" not in email or "." not in email.split("@")[-1]:
            skipped.append({"email": email, "reason": "invalid_email"})
            continue
        if email in seen_payload:
            skipped.append({"email": email, "reason": "duplicate_in_payload"})
            continue
        seen_payload.add(email)
        unique_candidates.append((name, email))

    current_seats = await db.users.count_documents(
        {"cohort_id": scoped_cohort, "app_role": {"$in": ["learner", None]}}
    )
    seat_limit = PILOT_MAX_SEATS_PER_COHORT

    imported: list[dict] = []
    emails_sent = 0
    for name, email in unique_candidates:
        existing = await db.users.find_one({"email": email}, {"_id": 1, "cohort_id": 1})
        if existing:
            skipped.append({"email": email, "reason": "already_exists"})
            continue
        if seat_limit > 0 and (current_seats + len(imported)) >= seat_limit:
            skipped.append({"email": email, "reason": "cohort_seat_cap_reached"})
            continue

        temp_pw = f"WwPilot!{secrets.token_urlsafe(8)}"
        now_ts = datetime.utcnow()
        user_doc = {
            "name": name,
            "email": email,
            "phone": "",
            "password_hash": hash_password(temp_pw),
            "role": "student",
            "app_role": "learner",
            "cohort_id": scoped_cohort,
            "age_confirmed_18_plus": False,
            "pilot_consent": False,
            "consent_version": "pilot_v1",
            "consented_at": None,
            "must_reset_password": True,
            "email_verified": True,
            "provisioned_by_instructor": True,
            "created_at": now_ts,
            "last_login": None,
            "profile": UserProfile().model_dump(),
            "settings": UserSettings().model_dump(),
        }
        user_doc["invite_status"] = "pending"
        user_doc["invite_last_sent_at"] = now_ts
        res = await db.users.insert_one(user_doc)
        setup_otp = generate_otp()
        await save_otp(email, setup_otp, "reset")
        sent_ok = bool(await send_pilot_welcome_email(email, name, scoped_cohort, setup_otp))
        inv_status = "sent" if sent_ok else "failed"
        await db.users.update_one(
            {"_id": res.inserted_id},
            {"$set": {"invite_status": inv_status, "invite_last_sent_at": datetime.utcnow()}},
        )
        if sent_ok:
            emails_sent += 1
        imported.append({
            "learner_id": str(res.inserted_id),
            "name": name,
            "email": email,
            "invite_status": inv_status,
        })

    emails_failed = len(imported) - emails_sent
    return {
        "cohort_id": scoped_cohort,
        "imported_count": len(imported),
        "emails_sent": emails_sent,
        "emails_failed": emails_failed,
        "skipped_count": len(skipped),
        "seat_limit": seat_limit,
        "seats_used": current_seats + len(imported),
        "imported": imported,
        "skipped": skipped,
    }


class TransferReleaseRequest(BaseModel):
    cohort_id: Optional[str] = None
    task_ids: List[str] = Field(default_factory=list)
    release_all: bool = False
    window_hours: Optional[int] = Field(default=None, ge=1, le=720)


@router.get("/cohort-settings")
async def get_cohort_settings(
    cohort_id: Optional[str] = Query(default=None),
    user=Depends(require_instructor),
):
    """Return transfer-brief release state for the instructor's cohort."""
    db = get_db()
    scoped_cohort = ensure_cohort_access(user, cohort_id)
    doc = await db.cohort_settings.find_one({"cohort_id": scoped_cohort}) or {}
    return {
        "cohort_id": scoped_cohort,
        "release_all_transfers": bool(doc.get("release_all_transfers", False)),
        "released_transfer_tasks": doc.get("released_transfer_tasks") or [],
        "released_at": doc["released_at"].isoformat() if hasattr(doc.get("released_at"), "isoformat") else None,
        "released_by": doc.get("released_by"),
        "expires_at": doc["expires_at"].isoformat() if hasattr(doc.get("expires_at"), "isoformat") else None,
    }


@router.post("/transfer-release")
async def update_transfer_release(
    payload: TransferReleaseRequest,
    user=Depends(require_instructor),
):
    """Release or lock unseen transfer assessments (PL1_B / PL7_B) for a cohort."""
    db = get_db()
    scoped_cohort = ensure_cohort_access(user, payload.cohort_id)
    allowed_transfer_ids = {tid for tid, (_, role) in CANONICAL_TASK_PAIRS.items() if role == "transfer_b"}
    clean_ids = sorted({tid for tid in (payload.task_ids or []) if tid in allowed_transfer_ids})
    now_ts = datetime.utcnow()
    expires_at = (now_ts + timedelta(hours=payload.window_hours)) if payload.window_hours else None

    update_doc = {
        "cohort_id": scoped_cohort,
        "release_all_transfers": bool(payload.release_all),
        "released_transfer_tasks": sorted(allowed_transfer_ids) if payload.release_all else clean_ids,
        "released_at": now_ts,
        "released_by": user.get("email") or user.get("id"),
        "expires_at": expires_at,
    }
    await db.cohort_settings.update_one(
        {"cohort_id": scoped_cohort},
        {"$set": update_doc},
        upsert=True,
    )
    return {
        "cohort_id": scoped_cohort,
        "release_all_transfers": update_doc["release_all_transfers"],
        "released_transfer_tasks": update_doc["released_transfer_tasks"],
        "released_at": now_ts.isoformat(),
        "expires_at": expires_at.isoformat() if expires_at else None,
    }


@router.post("/learners/{learner_id}/resend-invite")
async def resend_learner_invite(
    learner_id: str,
    cohort_id: Optional[str] = Query(default=None),
    user=Depends(require_instructor),
):
    """Regenerate a 6-digit setup code and re-attempt welcome email delivery for a cohort learner."""
    db = get_db()
    scoped_cohort = ensure_cohort_access(user, cohort_id)
    try:
        oid = ObjectId(learner_id)
    except InvalidId:
        raise HTTPException(status_code=400, detail="Invalid learner_id.")

    learner = await db.users.find_one({"_id": oid}, {"_id": 1, "name": 1, "email": 1, "cohort_id": 1})
    if not learner:
        raise HTTPException(status_code=404, detail="Learner not found.")
    if learner.get("cohort_id") != scoped_cohort:
        raise HTTPException(status_code=403, detail="Learner does not belong to your authorized cohort.")

    email = learner.get("email", "")
    name = learner.get("name", "Learner")
    setup_otp = generate_otp()
    await save_otp(email, setup_otp, "reset")
    sent_ok = bool(await send_pilot_welcome_email(email, name, scoped_cohort, setup_otp))
    inv_status = "sent" if sent_ok else "failed"
    now_ts = datetime.utcnow()
    await db.users.update_one(
        {"_id": oid},
        {"$set": {"invite_status": inv_status, "invite_last_sent_at": now_ts}},
    )
    return {
        "learner_id": str(oid),
        "email": email,
        "cohort_id": scoped_cohort,
        "invite_status": inv_status,
        "email_sent": sent_ok,
        "sent_at": now_ts.isoformat(),
    }


@router.post("/interventions/{learner_id}/nudge")
async def nudge_cohort_learner(
    learner_id: str,
    payload: Optional[NudgeLearnerRequest] = None,
    user=Depends(require_instructor),
):
    """Send a quiet, non-spammy in-app reminder to a cohort learner (24-hour cooldown enforced)."""
    db = get_db()
    req_cohort = payload.cohort_id if payload else None
    scoped_cohort = ensure_cohort_access(user, req_cohort)

    try:
        oid = ObjectId(learner_id)
    except InvalidId:
        raise HTTPException(status_code=400, detail="Invalid learner_id.")

    learner = await db.users.find_one({"_id": oid}, {"_id": 1, "name": 1, "email": 1, "cohort_id": 1, "app_role": 1})
    if not learner:
        raise HTTPException(status_code=404, detail="Learner not found.")
    if learner.get("cohort_id") != scoped_cohort:
        raise HTTPException(status_code=403, detail="Learner does not belong to your authorized cohort.")

    now = datetime.utcnow()
    cooldown_cutoff = now - timedelta(hours=24)
    recent_nudge = await db.notifications.find_one(
        {
            "user_id": learner_id,
            "type": "pilot_nudge",
            "created_at": {"$gte": cooldown_cutoff},
        }
    )
    if recent_nudge:
        raise HTTPException(
            status_code=429,
            detail="A quiet reminder was already sent to this learner within the last 24 hours.",
        )

    custom_msg = (payload.message or "").strip() if payload else ""
    body_text = custom_msg or (
        "Friendly check-in from your Placement Writing Lab trainer: complete your next writing draft "
        "or submit your revision pass in the Writing Lab to stay on track for this week's milestone."
    )

    notif_doc = {
        "user_id": learner_id,
        "type": "pilot_nudge",
        "title": "Placement Writing Lab Reminder",
        "message": body_text,
        "action_url": "/lab",
        "sent_by": user["email"],
        "cohort_id": scoped_cohort,
        "read": False,
        "created_at": now,
    }
    res = await db.notifications.insert_one(notif_doc)
    email_sent = False
    if payload and payload.send_email and learner.get("email"):
        email_sent = await send_pilot_nudge_email(
            to_email=learner["email"],
            name=learner.get("name", "Learner"),
            message=body_text,
            trainer_name=user.get("name") or user.get("email") or "Your Trainer",
        )
    return {
        "status": "sent",
        "notification_id": str(res.inserted_id),
        "learner_id": learner_id,
        "learner_name": learner.get("name", ""),
        "email_sent": email_sent,
        "cooldown_hours": 24,
        "created_at": now.isoformat(),
    }


@router.get("/export.pdf")
async def export_cohort_pdf(
    cohort_id: Optional[str] = Query(default=None),
    blind: bool = Query(default=False),
    user=Depends(require_instructor),
):
    """Generate a one-page executive Placement Writing Lab Cohort Outcome Report PDF."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet

    db = get_db()
    scoped_cohort = ensure_cohort_access(user, cohort_id)

    summary = await get_cohort_summary(cohort_id=scoped_cohort, user=user)
    interventions_res = await get_interventions(cohort_id=scoped_cohort, user=user)
    rows = interventions_res.get("interventions", [])

    # Readiness band breakdown across learners with scored averages
    job_ready = sum(1 for r in rows if r.get("avg_score") is not None and r["avg_score"] >= 8.0)
    developing = sum(1 for r in rows if r.get("avg_score") is not None and 6.0 <= r["avg_score"] < 8.0)
    needs_coaching = sum(1 for r in rows if r.get("avg_score") is not None and r["avg_score"] < 6.0)
    not_yet_scored = sum(1 for r in rows if r.get("avg_score") is None)
    total_learners = max(len(rows), 1)
    orig_flagged_learners = sum(1 for r in rows if (r.get("originality_flagged_count") or 0) > 0)

    alias_map = _blind_alias_map([r["learner_id"] for r in rows]) if blind else {}

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"WriteWisely Placement Outcome Report - {scoped_cohort}",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "WWTitle", parent=styles["Heading1"], fontSize=16, leading=20, textColor=colors.HexColor("#111113"), spaceAfter=4
    )
    sub_style = ParagraphStyle(
        "WWSub", parent=styles["Normal"], fontSize=9, leading=12, textColor=colors.HexColor("#52525B"), spaceAfter=10
    )
    sec_style = ParagraphStyle(
        "WWSec", parent=styles["Heading2"], fontSize=11, leading=14, textColor=colors.HexColor("#111113"), spaceBefore=8, spaceAfter=5
    )

    story = []
    mode_label = "Pseudonymous (Names & Emails Masked)" if blind else "Standard Cohort View"
    story.append(Paragraph("WriteWisely — Placement Writing Lab Outcome Report", title_style))
    story.append(
        Paragraph(
            f"Cohort: <b>{html.escape(scoped_cohort)}</b> &nbsp;|&nbsp; Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')} "
            f"&nbsp;|&nbsp; Rubric: {RUBRIC_VERSION} &nbsp;|&nbsp; Mode: {html.escape(mode_label)}",
            sub_style,
        )
    )

    # Executive KPI Table (explicit None checks so 0.0 renders as '0.0'; ASCII INR avoids ReportLab Helvetica tofu glyphs)
    uplift_val = summary.get("paired_uplift_delta")
    median_val = summary.get("paired_uplift_median")
    uplift_str = f"{'+' if uplift_val > 0 else ''}{uplift_val}" if uplift_val is not None else "N/A"
    median_str = f"{'+' if median_val > 0 else ''}{median_val}" if median_val is not None else "N/A"
    p_base = summary.get("paired_baseline_avg")
    p_trans = summary.get("paired_transfer_avg")
    p_base_s = f"{p_base:.1f}" if p_base is not None else "N/A"
    p_trans_s = f"{p_trans:.1f}" if p_trans is not None else "N/A"
    cost_tel = summary.get("cost_telemetry") or {}
    kpi_data = [
        ["Enrolled / Starters", "2-Loop Revision Rate", "Matched Pair Uplift", "Est. AI Cost / Review"],
        [
            f"{summary.get('active_starters', 0)}/{summary.get('enrolled_learners', 0)} ({summary.get('starters_pct', 0)}%)",
            f"{summary.get('revision_completion_pct', 0)}% ({summary.get('revision_loop_completers', 0)} learners)",
            f"{p_base_s} -> {p_trans_s} (Mean {uplift_str}, Med {median_str}, n={summary.get('paired_learners_count', 0)}, Drop={summary.get('baseline_only_dropout_count', 0)})",
            f"Est. Med INR {cost_tel.get('median_cost_inr', 0.0)} | p95 INR {cost_tel.get('p95_cost_inr', 0.0)}",
        ],
    ]
    kpi_tbl = Table(kpi_data, colWidths=[44 * mm, 44 * mm, 48 * mm, 42 * mm])
    kpi_tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#18181B")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 8),
            ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#F4F4F5")),
            ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
            ("FONTSIZE", (0, 1), (-1, 1), 8.5),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D4D4D8")),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ])
    )
    story.append(kpi_tbl)
    story.append(Spacer(1, 6))

    # Writing-Practice Band Distribution (honest uncalibrated practice rubric framing)
    story.append(Paragraph("Writing-Practice Band Distribution (Practice Rubric)", sec_style))
    band_data = [
        ["Writing-Practice Band", "Score Range", "Learners", "% of Cohort"],
        ["Strong (Practice Band)", "8.0 - 10.0", str(job_ready), f"{round(job_ready / total_learners * 100, 1)}%"],
        ["Developing (Practice Band)", "6.0 - 7.9", str(developing), f"{round(developing / total_learners * 100, 1)}%"],
        ["Needs Coaching (Practice Band)", "< 6.0", str(needs_coaching), f"{round(needs_coaching / total_learners * 100, 1)}%"],
        ["Not Yet Scored / Unstarted", "Unscored / None", str(not_yet_scored), f"{round(not_yet_scored / total_learners * 100, 1)}%"],
    ]
    band_tbl = Table(band_data, colWidths=[58 * mm, 40 * mm, 40 * mm, 40 * mm])
    band_tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E4E4E7")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D4D4D8")),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ])
    )
    story.append(band_tbl)
    story.append(Spacer(1, 6))

    # Top Learners Snapshot (capped at 15 rows to stay crisp 1-page)
    story.append(Paragraph(f"Cohort Learner Snapshot (showing {min(len(rows), 15)} of {len(rows)})", sec_style))
    learner_rows = [["Learner", "Submissions", "Revisions", "Verified Avg", "Status / Flags"]]
    for r in rows[:15]:
        display_name = alias_map.get(r["learner_id"], "Learner #00") if blind else (r.get("name") or "Learner")
        avg_s = f"{r['avg_score']}/10" if r.get("avg_score") is not None else "—"
        flags_s = ", ".join((r.get("flags") or [])[:2])
        learner_rows.append([
            display_name[:32],
            str(r.get("total_submissions", 0)),
            str(r.get("revision_count", 0)),
            avg_s,
            flags_s[:48],
        ])
    if len(learner_rows) == 1:
        learner_rows.append(["No learners enrolled yet", "0", "0", "—", "—"])

    l_tbl = Table(learner_rows, colWidths=[46 * mm, 24 * mm, 22 * mm, 24 * mm, 62 * mm])
    l_tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E4E4E7")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D4D4D8")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FAFAFA")]),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ])
    )
    story.append(l_tbl)
    story.append(Spacer(1, 8))
    retention_days = int(summary.get("retention_policy_days", 0) or 0)
    retention_label = (
        f"Draft retention: {retention_days} days."
        if retention_days > 0
        else "Draft auto-deletion: Disabled."
    )
    story.append(
        Paragraph(
            f"Note: Unscored or failed evaluations ({summary.get('unscored_queue_count', 0)} queued) are strictly excluded "
            f"from score averages. Total cohort AI spend: INR {cost_tel.get('total_cost_inr', 0.0)} "
            f"across {cost_tel.get('evaluated_count', 0)} evaluated drafts. {retention_label} "
            f"Originality signal flags: {orig_flagged_learners} learner(s) had >=1 submission "
            f"with <70% typed ratio or large paste (>=40 chars).",
            sub_style,
        )
    )

    doc.build(story)
    buf.seek(0)
    filename = f"writewisely-outcome-{_safe_filename_segment(scoped_cohort)}{'-blind' if blind else ''}.pdf"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class ReviewAiLabAttemptRequest(BaseModel):
    status: str = Field(..., pattern="^(approved|needs_revision|flagged)$")
    note: Optional[str] = Field(default="", max_length=1500)


class CreateInstructorInviteRequest(BaseModel):
    cohort_id: Optional[str] = Field(default=None, max_length=80)
    target_email: Optional[str] = Field(default=None, max_length=254)
    expires_in_hours: int = Field(default=72, ge=1, le=720)
    note: Optional[str] = Field(default="", max_length=300)


async def _collect_ai_lab_evidence(
    db,
    scoped_cohort: str,
    blind: bool = False,
    mission_id: Optional[str] = None,
    limit: Optional[int] = 100,
) -> dict:
    learners = await db.users.find(
        {"cohort_id": scoped_cohort, "app_role": {"$nin": ["instructor", "admin"]}}
    ).to_list(length=None)
    learner_map = {str(u["_id"]): u for u in learners}
    learner_ids = list(learner_map.keys())

    attempts = []
    if learner_ids:
        q: dict = {
            "user_id": {"$in": learner_ids},
            "$or": [
                {"cohort_id": scoped_cohort},
                {"cohort_id": None},
                {"cohort_id": {"$exists": False}},
            ],
        }
        if mission_id and mission_id.strip():
            q["mission_id"] = mission_id.strip()
        attempts = await db.ai_lab_attempts.find(q).sort("updated_at", -1).to_list(length=None)

    alias_map = _blind_alias_map([a["user_id"] for a in attempts]) if blind else {}
    run_counts: dict[str, int] = {}
    if attempts:
        attempt_ids = [str(a["_id"]) for a in attempts]
        runs = await db.ai_lab_runs.find({"attempt_id": {"$in": attempt_ids}}).to_list(length=None)
        for r in runs:
            aid = str(r.get("attempt_id", ""))
            run_counts[aid] = run_counts.get(aid, 0) + 1

    items = []
    submitted_scores = []
    privacy_flagged_count = 0
    for a in attempts:
        uid = a["user_id"]
        aid = str(a["_id"])
        learner = learner_map.get(uid, {})
        ev = a.get("evaluation") or {}
        cap = ev.get("learner_capability") or {}
        checks = ev.get("output_checks") or {}
        score_100 = cap.get("weighted_score_100")
        priv_flag = bool(cap.get("privacy_needs_review", False))
        if isinstance(score_100, (int, float)):
            submitted_scores.append(float(score_100))
        if priv_flag:
            privacy_flagged_count += 1

        tr_at = a.get("trainer_reviewed_at")
        items.append({
            "attempt_id": aid,
            "learner_name": alias_map[uid] if blind else learner.get("name", "Learner"),
            "learner_email": "redacted" if blind else learner.get("email", ""),
            "mission_id": a.get("mission_id", ""),
            "mission_version": a.get("mission_version", ""),
            "status": a.get("status", "in_progress"),
            "run_count": run_counts.get(aid, 0),
            "selected_card_ids": a.get("selected_card_ids", []),
            "weighted_score_100": score_100,
            "checks_passed": checks.get("passed"),
            "checks_total": checks.get("total"),
            "privacy_needs_review": priv_flag,
            "critique_excerpt": "" if blind else (a.get("critique_text") or "")[:180],
            "final_note_excerpt": "" if blind else (a.get("final_note_text") or "")[:220],
            "submitted_run_id": a.get("submitted_run_id"),
            "context_snapshot_hash": a.get("context_snapshot_hash"),
            "trainer_review_status": a.get("trainer_review_status"),
            "trainer_note": "" if blind else (a.get("trainer_note") or ""),
            "trainer_reviewed_at": tr_at.isoformat() if hasattr(tr_at, "isoformat") else tr_at,
            "submitted_at": a.get("submitted_at") or a.get("updated_at"),
        })

    avg_score = round(sum(submitted_scores) / len(submitted_scores), 1) if submitted_scores else None
    returned_items = items[:limit] if isinstance(limit, int) and limit >= 0 else items
    return {
        "cohort_id": scoped_cohort,
        "blind": blind,
        "total_attempts": len(items),
        "returned_count": len(returned_items),
        "submitted_count": sum(1 for i in items if i["status"] == "submitted"),
        "avg_capability_score_100": avg_score,
        "privacy_flagged_count": privacy_flagged_count,
        "items": returned_items,
    }


@router.get("/ai-lab-evidence")
async def get_ai_lab_evidence(
    cohort_id: Optional[str] = None,
    blind: bool = False,
    mission_id: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=500),
    user=Depends(require_instructor),
):
    """Cohort summary of AI Communication Lab attempts, auto-check flags, and trainer review state."""
    db = get_db()
    scoped_cohort = ensure_cohort_access(user, cohort_id)
    return await _collect_ai_lab_evidence(
        db,
        scoped_cohort=scoped_cohort,
        blind=blind,
        mission_id=mission_id,
        limit=limit,
    )


@router.post("/ai-lab-evidence/{attempt_id}/review")
async def review_ai_lab_attempt(
    attempt_id: str,
    data: ReviewAiLabAttemptRequest,
    cohort_id: Optional[str] = None,
    user=Depends(require_instructor),
):
    """Record a trainer review decision (approved / needs_revision / flagged) and note on a cohort AI Lab attempt."""
    db = get_db()
    scoped_cohort = ensure_cohort_access(user, cohort_id)
    try:
        oid = ObjectId(attempt_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid attempt_id")

    attempt = await db.ai_lab_attempts.find_one({"_id": oid})
    if not attempt:
        raise HTTPException(status_code=404, detail="AI Lab attempt not found")

    # Verify attempt belongs to a learner in scoped_cohort and matches attempt.cohort_id if set
    attempt_cohort = attempt.get("cohort_id")
    if attempt_cohort and attempt_cohort != scoped_cohort:
        raise HTTPException(status_code=403, detail="Attempt belongs to a different cohort")

    learner = None
    try:
        learner = await db.users.find_one({"_id": ObjectId(attempt["user_id"])})
    except Exception:
        learner = None
    if not learner or learner.get("cohort_id") != scoped_cohort:
        raise HTTPException(status_code=403, detail="Learner is outside your cohort scope")

    now = datetime.utcnow()
    clean_note = (data.note or "").strip()
    await db.ai_lab_attempts.update_one(
        {"_id": oid},
        {
            "$set": {
                "trainer_review_status": data.status,
                "trainer_note": clean_note,
                "trainer_reviewed_at": now,
                "trainer_reviewed_by": user["id"],
                "updated_at": now,
            }
        },
    )
    return {
        "attempt_id": attempt_id,
        "cohort_id": scoped_cohort,
        "trainer_review_status": data.status,
        "trainer_note": clean_note,
        "trainer_reviewed_at": now.isoformat(),
        "trainer_reviewed_by": user["id"],
    }


@router.post("/invites")
async def create_instructor_invite(
    data: CreateInstructorInviteRequest,
    user=Depends(require_instructor),
):
    """Mint a single-use, expiring, cohort-scoped trainer invite token."""
    db = get_db()
    scoped_cohort = ensure_cohort_access(user, data.cohort_id)
    now = datetime.utcnow()
    expires_at = now + timedelta(hours=data.expires_in_hours)
    token = f"WW-TR-{secrets.token_urlsafe(18)}"
    doc = {
        "token_hash": hashlib.sha256(token.encode("utf-8")).hexdigest(),
        "cohort_id": scoped_cohort,
        "target_email": (data.target_email or "").strip().lower() or None,
        "created_by": user["id"],
        "created_at": now,
        "expires_at": expires_at,
        "used_at": None,
        "used_by": None,
        "note": (data.note or "").strip(),
    }
    await db.instructor_invites.insert_one(doc)
    return {
        "invite_token": token,
        "cohort_id": scoped_cohort,
        "expires_at": expires_at.isoformat(),
        "single_use": True,
    }


@router.get("/ai-lab-evidence/export.csv")
async def export_ai_lab_evidence_csv(
    cohort_id: Optional[str] = None,
    blind: bool = False,
    mission_id: Optional[str] = None,
    user=Depends(require_instructor),
):
    """Export ALL cohort AI Communication Lab evidence as a formula-safe CSV (no 100-row cap)."""
    db = get_db()
    scoped_cohort = ensure_cohort_access(user, cohort_id)
    evidence = await _collect_ai_lab_evidence(
        db,
        scoped_cohort=scoped_cohort,
        blind=blind,
        mission_id=mission_id,
        limit=None,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "cohort_id",
        "learner_name",
        "learner_email",
        "attempt_id",
        "mission_id",
        "status",
        "run_count",
        "selected_card_ids",
        "weighted_score_100",
        "checks_passed",
        "checks_total",
        "privacy_needs_review",
        "trainer_review_status",
        "trainer_note",
        "submitted_at",
    ])
    for item in evidence.get("items", []):
        sub_at = item.get("submitted_at")
        sub_str = sub_at.isoformat() if hasattr(sub_at, "isoformat") else (str(sub_at) if sub_at else "")
        writer.writerow(_csv_safe_row([
            scoped_cohort,
            item.get("learner_name", ""),
            item.get("learner_email", ""),
            item.get("attempt_id", ""),
            item.get("mission_id", ""),
            item.get("status", ""),
            item.get("run_count", 0),
            " ".join(item.get("selected_card_ids") or []),
            item.get("weighted_score_100") if item.get("weighted_score_100") is not None else "",
            item.get("checks_passed") if item.get("checks_passed") is not None else "",
            item.get("checks_total") if item.get("checks_total") is not None else "",
            "yes" if item.get("privacy_needs_review") else "no",
            item.get("trainer_review_status") or "",
            item.get("trainer_note") or "",
            sub_str,
        ]))
    buf.seek(0)
    mission_suffix = f"-{_safe_filename_segment(mission_id)}" if mission_id and mission_id.strip() else ""
    filename = f"writewisely-ai-lab-{_safe_filename_segment(scoped_cohort)}{mission_suffix}{'-blind' if blind else ''}.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
