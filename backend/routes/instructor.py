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
import secrets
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
            "originality_flagged_count": flagged_orig,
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
        ])

    buf.seek(0)
    filename = f"writewisely-cohort-{scoped_cohort}{'-blind' if blind else ''}.csv"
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
        res = await db.users.insert_one(user_doc)
        setup_otp = generate_otp()
        await save_otp(email, setup_otp, "reset")
        if await send_pilot_welcome_email(email, name, scoped_cohort, setup_otp):
            emails_sent += 1
        imported.append({"learner_id": str(res.inserted_id), "name": name, "email": email})

    return {
        "cohort_id": scoped_cohort,
        "imported_count": len(imported),
        "emails_sent": emails_sent,
        "skipped_count": len(skipped),
        "seat_limit": seat_limit,
        "seats_used": current_seats + len(imported),
        "imported": imported,
        "skipped": skipped,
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
    mode_label = "Blind-Redacted (PII Removed)" if blind else "Standard Cohort View"
    story.append(Paragraph("WriteWisely — Placement Writing Lab Outcome Report", title_style))
    story.append(
        Paragraph(
            f"Cohort: <b>{scoped_cohort}</b> &nbsp;|&nbsp; Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')} "
            f"&nbsp;|&nbsp; Rubric: {RUBRIC_VERSION} &nbsp;|&nbsp; Mode: {mode_label}",
            sub_style,
        )
    )

    # Executive KPI Table
    uplift_val = summary.get("paired_uplift_delta")
    uplift_str = f"{'+' if (uplift_val or 0) > 0 else ''}{uplift_val}" if uplift_val is not None else "N/A"
    cost_tel = summary.get("cost_telemetry") or {}
    kpi_data = [
        ["Enrolled / Starters", "2-Loop Revision Rate", "Paired Baseline -> Transfer", "AI Cost / Review (INR)"],
        [
            f"{summary.get('active_starters', 0)}/{summary.get('enrolled_learners', 0)} ({summary.get('starters_pct', 0)}%)",
            f"{summary.get('revision_completion_pct', 0)}% ({summary.get('revision_loop_completers', 0)} learners)",
            f"{summary.get('paired_baseline_avg') or '—'} -> {summary.get('paired_transfer_avg') or '—'} (Δ {uplift_str}, n={summary.get('paired_learners_count', 0)})",
            f"Med ₹{cost_tel.get('median_cost_inr', 0.0)} | p95 ₹{cost_tel.get('p95_cost_inr', 0.0)}",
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

    # Readiness Bands
    story.append(Paragraph("Readiness Band Distribution", sec_style))
    band_data = [
        ["Readiness Band", "Score Range", "Learners", "% of Cohort"],
        ["Job-Ready", "8.0 – 10.0", str(job_ready), f"{round(job_ready / total_learners * 100, 1)}%"],
        ["Developing", "6.0 – 7.9", str(developing), f"{round(developing / total_learners * 100, 1)}%"],
        ["Needs Coaching", "< 6.0", str(needs_coaching), f"{round(needs_coaching / total_learners * 100, 1)}%"],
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
    story.append(
        Paragraph(
            f"Note: Unscored or failed evaluations ({summary.get('unscored_queue_count', 0)} queued) are strictly excluded "
            f"from score averages. Total cohort AI spend: ₹{cost_tel.get('total_cost_inr', 0.0)} "
            f"across {cost_tel.get('evaluated_count', 0)} evaluated drafts. Draft TTL policy: "
            f"{summary.get('retention_policy_days', 0)} days. "
            f"Originality signal flags: {orig_flagged_learners} learner(s) had >=1 submission "
            f"with <70% typed ratio or large paste (>=40 chars).",
            sub_style,
        )
    )

    doc.build(story)
    buf.seek(0)
    filename = f"writewisely-outcome-{scoped_cohort}{'-blind' if blind else ''}.pdf"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
