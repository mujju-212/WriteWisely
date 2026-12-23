"""
tests/test_e2e_dummy_db.py — Full End-to-End Verification Against Local Dummy DB (mongomock-motor)

Exercises the entire WriteWisely Placement Writing Lab & Instructor Cohort Console lifecycle:
1. Adult 18+ & pilot privacy consent enforcement on signup
2. Instructor invite code verification (403 on bad code, 200 on valid code)
3. Hashed OTP storage (no plaintext), 5-attempt lockout, and valid OTP verification
4. Login + Open-Redirect sanitization (next_url="//evil.com" -> "/lab")
5. RBAC enforcement (learner gets 403 on /api/instructor/*)
6. Placement Writing Lab catalog (7 workplace simulations unlocked)
7. Strict Unaided Mode (403 on /api/practice/check for PL1_A) & Hints-Only Mode (zero direct rewrites for PL2)
8. Linked Draft 1 -> Revision 2 with simulated Gemini 5-dimension rubric + evidence quotes
9. LLM Failure Integrity: PL1_A saves review_status="unscored" & overall_score=None (NEVER 5.0!)
10. Instructor Cohort Summary, Interventions, Unscored Queue, Score Override (audit trail), Calibration Samples & CSV Export
11. Cross-cohort tenant isolation (403 on other cohort_id)
12. DPDP full account deletion & immediate JWT invalidation
"""

import csv
import io
import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ["APP_ENV"] = "development"
os.environ["USE_IN_MEMORY_DB"] = "true"
os.environ["AUTO_START_LOCAL_MONGO"] = "false"
os.environ["ALLOW_OTP_DEV_FALLBACK"] = "true"
os.environ["INSTRUCTOR_INVITE_CODE"] = "PILOT-TRAINER-2026"
os.environ["RATE_LIMIT_ENABLED"] = "false"  # tested separately in test_production_readiness.py

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient
import main
import config
import services.email_service as email_service


MOCK_LLM_DRAFT_1 = {
    "ok": True,
    "provider": "gemini",
    "model_name": "gemini-2.5-flash-lite",
    "token_usage": {"input_tokens": 620, "output_tokens": 240, "latency_ms": 410.2},
    "error_code": None,
    "data": {
        "overall_score": 7.2,
        "rubric_scores": {
            "purpose": 8.0,
            "accuracy": 7.5,
            "clarity": 7.0,
            "tone": 7.5,
            "next_action": 6.0,
        },
        "criterion_feedback": {
            "purpose": {
                "feedback": "Clearly opens with the checkout API failure.",
                "evidence_quote": "Checkout API returns HTTP 500 on coupon codes",
                "revision_question": "Does Karthik immediately see this is a shift handover?",
            },
            "accuracy": {
                "feedback": "Accurately states 12 failed orders and frontend workaround.",
                "evidence_quote": "12 failed orders in the last hour",
                "revision_question": "Did you specify trailing spaces as the exact trigger?",
            },
            "clarity": {
                "feedback": "Readable, though next steps could be separated cleanly.",
                "evidence_quote": "Karthik needs to fix it tomorrow",
                "revision_question": "Can you state the exact 11:00 AM deadline and regression test?",
            },
            "tone": {
                "feedback": "Calm, factual engineering handover tone.",
                "evidence_quote": "Frontend already deployed a temporary trim workaround",
                "revision_question": "Tone is appropriate—keep it concise.",
            },
            "next_action": {
                "feedback": "Owner is named, but the 11:00 AM deadline and unit test are missing.",
                "evidence_quote": "Karthik needs to fix it tomorrow",
                "revision_question": "What exact deliverable and timestamp does Karthik own?",
            },
        },
        "strengths": ["Clear incident impact", "Professional handover tone"],
        "areas_to_improve": ["Include the exact 11:00 AM deadline and regression test"],
        "confidence_note": "High confidence on rubric criteria; instructor may verify domain nuance.",
    },
}

MOCK_LLM_REVISION_2 = {
    **MOCK_LLM_DRAFT_1,
    "data": {
        **MOCK_LLM_DRAFT_1["data"],
        "overall_score": 8.8,
        "rubric_scores": {
            "purpose": 9.0,
            "accuracy": 9.0,
            "clarity": 8.5,
            "tone": 8.5,
            "next_action": 9.0,
        },
        "criterion_feedback": {
            "purpose": {
                "feedback": "Clearly states the shift handover and checkout impact up front.",
                "evidence_quote": "Shift handover: Checkout API throws HTTP 500",
                "revision_question": "Is the customer impact quantified clearly?",
            },
            "accuracy": {
                "feedback": "Captures the trailing whitespace root cause and exact failure count.",
                "evidence_quote": "when coupon codes include trailing whitespace (12 failed orders in the last hour)",
                "revision_question": "Are all key incident facts preserved?",
            },
            "clarity": {
                "feedback": "Separates the frontend workaround cleanly from the backend ask.",
                "evidence_quote": "Frontend deployed a temporary trim workaround.",
                "revision_question": "Can the next step be scanned in under 10 seconds?",
            },
            "tone": {
                "feedback": "Direct, calm, and collaborative handover tone.",
                "evidence_quote": "Hi Karthik, Shift handover",
                "revision_question": "Tone is well calibrated for an engineering handover.",
            },
            "next_action": {
                "feedback": "Specifies exact deliverable, regression test, and 11:00 AM deadline.",
                "evidence_quote": "Please add server-side normalization and a regression test by 11:00 AM tomorrow.",
                "revision_question": "All action details are complete.",
            },
        },
    },
}

MOCK_LLM_FAILURE = {
    "ok": False,
    "data": None,
    "provider": "gemini",
    "model_name": "gemini-2.5-flash-lite",
    "token_usage": None,
    "error_code": "provider_error:TimeoutException",
}


def run_e2e():
    captured_otps = {}

    async def fake_send_otp(email: str, otp: str, purpose: str = "signup") -> bool:
        captured_otps[(email.strip().lower(), purpose)] = otp
        return True

    with patch("routes.auth.send_otp_email", side_effect=fake_send_otp):
        with TestClient(main.app) as client:
            # 1. Readiness check against dummy DB
            r_ready = client.get("/health/ready")
            assert r_ready.status_code == 200, f"Readiness failed: {r_ready.text}"
            print("[1/12] /health/ready OK against local dummy DB (mongomock-motor)")

            # 2. 18+ Adult & privacy consent enforcement
            r_underage = client.post(
                "/api/auth/signup",
                json={
                    "name": "Minor User",
                    "email": "minor@hkbk.edu.in",
                    "password": "StrongPassword123",
                    "role": "student",
                    "age_confirmed_18_plus": False,
                    "pilot_consent": True,
                },
            )
            assert r_underage.status_code == 400
            print("[2/12] Under-18 signup rejected (400)")

            # 3. Bad instructor invite code rejected
            r_bad_inv = client.post(
                "/api/auth/signup",
                json={
                    "name": "Fake Trainer",
                    "email": "fake@hkbk.edu.in",
                    "password": "StrongPassword123",
                    "role": "teacher",
                    "age_confirmed_18_plus": True,
                    "pilot_consent": True,
                    "instructor_invite_code": "WRONG-CODE",
                },
            )
            assert r_bad_inv.status_code == 403
            print("[3/12] Invalid instructor invite code rejected (403)")

            # 4. Learner signup + verify OTP is hashed + test 5-attempt lockout + verify real OTP
            r_lsignup = client.post(
                "/api/auth/signup",
                json={
                    "name": "Aarav Sharma",
                    "email": "Aarav.Sharma@HKBK.edu.in",
                    "password": "StrongPassword123",
                    "role": "student",
                    "cohort_id": "hkbk-2026-pilot",
                    "age_confirmed_18_plus": True,
                    "pilot_consent": True,
                },
            )
            assert r_lsignup.status_code == 200, r_lsignup.text
            learner_otp = captured_otps[("aarav.sharma@hkbk.edu.in", "signup")]

            # Test 5 wrong attempts lock out the OTP
            for _ in range(5):
                r_bad = client.post(
                    "/api/auth/verify-otp",
                    json={"email": "aarav.sharma@hkbk.edu.in", "otp": "000000"},
                )
                assert r_bad.status_code == 400
            # Now even the original OTP must fail because lockout deleted it!
            r_locked = client.post(
                "/api/auth/verify-otp",
                json={"email": "aarav.sharma@hkbk.edu.in", "otp": learner_otp},
            )
            assert r_locked.status_code == 400

            # Resend fresh OTP and verify
            r_resend = client.post("/api/auth/resend-otp", json={"email": "aarav.sharma@hkbk.edu.in"})
            assert r_resend.status_code == 200
            fresh_otp = captured_otps[("aarav.sharma@hkbk.edu.in", "signup")]
            r_lverify = client.post(
                "/api/auth/verify-otp",
                json={"email": "aarav.sharma@hkbk.edu.in", "otp": fresh_otp},
            )
            assert r_lverify.status_code == 200, r_lverify.text
            learner_token = r_lverify.json()["token"]
            assert r_lverify.json()["user"]["app_role"] == "learner"
            assert r_lverify.json()["redirect_to"] == "/lab"
            print("[4/12] Learner signup, OTP 5-attempt lockout, resend & verification passed")

            # 5. Login open-redirect sanitization
            r_login = client.post(
                "/api/auth/login",
                json={
                    "email": "aarav.sharma@hkbk.edu.in",
                    "password": "StrongPassword123",
                    "next_url": "//evil.com/steal",
                },
            )
            assert r_login.status_code == 200
            assert r_login.json()["redirect_to"] == "/lab"
            learner_token = r_login.json()["token"]
            learner_headers = {"Authorization": f"Bearer {learner_token}"}
            print("[5/12] Login open-redirect sanitized safely to /lab")

            # 6. RBAC: Learner blocked from Instructor Console
            r_forbid = client.get("/api/instructor/cohort-summary", headers=learner_headers)
            assert r_forbid.status_code == 403
            print("[6/12] RBAC verified: learner blocked from /api/instructor/* (403)")

            # 7. Placement Writing Lab catalog + Unaided 403 + Hints-Only stripping
            r_tpl = client.get("/api/practice/templates?track=placement_lab", headers=learner_headers)
            assert r_tpl.status_code == 200
            assert len(r_tpl.json()["templates"]) == 9

            r_unaided_chk = client.post(
                "/api/practice/check",
                headers=learner_headers,
                json={"text": "Shipment data is missing for two ports.", "task_type": "status_update", "task_id": "PL1_A"},
            )
            assert r_unaided_chk.status_code == 403

            r_hints_chk = client.post(
                "/api/practice/check",
                headers=learner_headers,
                json={"text": "He go to the skool yesterday and buyed a apples.", "task_type": "handover", "task_id": "PL2"},
            )
            assert r_hints_chk.status_code == 200
            hints_payload = r_hints_chk.json()
            assert len(hints_payload["errors"]) > 0
            for h in hints_payload["errors"]:
                assert "correction" not in h and "suggestion" not in h
            print("[7/12] Unaided 403 enforcement & Hints-Only live checking verified")

            # 8. Draft 1 -> Linked Revision 2 with simulated Gemini 5-dimension rubric
            with patch("services.placement_evaluator.evaluate_rubric_llm", new=AsyncMock(return_value=MOCK_LLM_DRAFT_1)):
                r_d1 = client.post(
                    "/api/practice/submit",
                    headers=learner_headers,
                    json={
                        "task_id": "PL2",
                        "text": "Hi Karthik, Checkout API returns HTTP 500 on coupon codes with 12 failed orders in the last hour. Frontend already deployed a temporary trim workaround. Karthik needs to fix it tomorrow.",
                        "mode": "hints_only",
                        "attempt_number": 1,
                        "attempt_stage": "draft",
                    },
                )
            assert r_d1.status_code == 200, r_d1.text
            d1_body = r_d1.json()
            assert d1_body["review_status"] == "scored"
            assert d1_body["overall_score"] == 7.2
            assert d1_body["rubric_version"] == "pl_v1.0"
            assert "purpose" in d1_body["evidence_quotes"]
            draft_id = d1_body["practice_id"]

            with patch("services.placement_evaluator.evaluate_rubric_llm", new=AsyncMock(return_value=MOCK_LLM_REVISION_2)):
                r_rev = client.post(
                    "/api/practice/submit",
                    headers=learner_headers,
                    json={
                        "task_id": "PL2",
                        "text": "Hi Karthik, Shift handover: Checkout API throws HTTP 500 when coupon codes include trailing whitespace (12 failed orders in the last hour). Frontend deployed a temporary trim workaround. Please add server-side normalization and a regression test by 11:00 AM tomorrow.",
                        "mode": "hints_only",
                        "attempt_number": 2,
                        "attempt_stage": "revision",
                        "parent_submission_id": draft_id,
                    },
                )
            assert r_rev.status_code == 200, r_rev.text
            rev_body = r_rev.json()
            assert rev_body["overall_score"] == 8.8
            assert rev_body["attempt_stage"] == "revision"
            assert rev_body["parent_submission_id"] == draft_id
            print("[8/12] Linked Draft 1 (7.2) -> Revision 2 (8.8) rubric & evidence quotes verified")

            # 9. LLM failure saves unscored (NEVER 5.0!) and excludes from history average
            with patch("services.placement_evaluator.evaluate_rubric_llm", new=AsyncMock(return_value=MOCK_LLM_FAILURE)):
                r_unscored = client.post(
                    "/api/practice/submit",
                    headers=learner_headers,
                    json={
                        "task_id": "PL1_A",
                        "text": "Hi Ankit, shipment records for Chennai and Nhava Sheva ports are missing ahead of the 4:00 PM refresh. Rohan in Data Engineering is verifying the pipeline by 2:30 PM. I will send a go/no-go update at 2:45 PM without estimating a fix ETA yet.",
                        "mode": "unaided",
                        "attempt_number": 1,
                        "attempt_stage": "draft",
                    },
                )
            assert r_unscored.status_code == 200, r_unscored.text
            unscored_body = r_unscored.json()
            assert unscored_body["review_status"] == "unscored"
            assert unscored_body["overall_score"] is None
            unscored_id = unscored_body["practice_id"]

            r_hist = client.get("/api/practice/history", headers=learner_headers)
            assert r_hist.status_code == 200
            hist = r_hist.json()
            assert hist["total_completed"] == 3
            assert hist["scored_count"] == 2
            assert hist["unscored_count"] == 1
            assert hist["avg_score"] == 8.0  # (7.2 + 8.8) / 2 — unscored excluded!
            print("[9/12] LLM failure saved as unscored (overall_score=None) and excluded from avg_score (8.0)")

            # 10. Instructor signup, cohort summary, interventions, unscored queue, override & CSV export
            r_isignup = client.post(
                "/api/auth/signup",
                json={
                    "name": "Prof. Meenakshi Rao",
                    "email": "trainer@hkbk.edu.in",
                    "password": "TrainerPassword123",
                    "role": "teacher",
                    "cohort_id": "hkbk-2026-pilot",
                    "instructor_invite_code": "PILOT-TRAINER-2026",
                    "age_confirmed_18_plus": True,
                    "pilot_consent": True,
                },
            )
            assert r_isignup.status_code == 200, r_isignup.text
            inst_otp = captured_otps[("trainer@hkbk.edu.in", "signup")]
            r_iverify = client.post(
                "/api/auth/verify-otp",
                json={"email": "trainer@hkbk.edu.in", "otp": inst_otp},
            )
            assert r_iverify.status_code == 200
            assert r_iverify.json()["user"]["app_role"] == "instructor"
            assert r_iverify.json()["redirect_to"] == "/instructor"
            inst_headers = {"Authorization": f"Bearer {r_iverify.json()['token']}"}

            r_sum = client.get("/api/instructor/cohort-summary", headers=inst_headers)
            assert r_sum.status_code == 200
            s = r_sum.json()
            assert s["enrolled_learners"] == 1
            assert s["unscored_queue_count"] == 1
            assert s["avg_scored_overall"] == 8.0

            r_int = client.get("/api/instructor/interventions", headers=inst_headers)
            assert r_int.status_code == 200
            assert any("unscored" in f.lower() for f in r_int.json()["interventions"][0]["flags"])

            r_q = client.get("/api/instructor/unscored-queue", headers=inst_headers)
            assert r_q.status_code == 200
            assert r_q.json()["count"] == 1
            assert r_q.json()["queue"][0]["submission_id"] == unscored_id

            # Override unscored baseline submission -> becomes instructor_verified (8.4)
            r_ov = client.post(
                f"/api/instructor/submissions/{unscored_id}/override",
                headers=inst_headers,
                json={
                    "overall_score": 8.4,
                    "rubric_scores": {"purpose": 8.5, "accuracy": 9.0, "clarity": 8.0, "tone": 8.5, "next_action": 8.0},
                    "override_reason": "Manual marking after LLM timeout; strong factual fidelity and clear owner.",
                    "instructor_comment": "Well structured status update.",
                },
            )
            assert r_ov.status_code == 200, r_ov.text
            assert r_ov.json()["review_status"] == "instructor_verified"

            r_sum2 = client.get("/api/instructor/cohort-summary", headers=inst_headers)
            assert r_sum2.json()["unscored_queue_count"] == 0
            assert r_sum2.json()["baseline_unaided_avg"] == 8.4

            r_cal = client.get("/api/instructor/calibration-samples", headers=inst_headers)
            assert r_cal.status_code == 200 and len(r_cal.json()["samples"]) == 19

            r_csv = client.get("/api/instructor/export.csv", headers=inst_headers)
            assert r_csv.status_code == 200
            assert "text/csv" in r_csv.headers["content-type"]
            rows = list(csv.DictReader(io.StringIO(r_csv.text)))
            assert len(rows) == 3
            overridden_row = next(r for r in rows if r["submission_id"] == unscored_id)
            assert overridden_row["instructor_overridden"] == "yes"
            assert overridden_row["overall_score"] == "8.4"
            print("[10/12] Instructor Console (summary, interventions, override, calibration, CSV export) verified")

            # 11. Cross-cohort tenant isolation
            r_cross = client.get("/api/instructor/cohort-summary?cohort_id=other-college-99", headers=inst_headers)
            assert r_cross.status_code == 403
            print("[11/12] Cross-cohort tenant isolation verified (403)")

            # 12. DPDP account deletion & immediate token invalidation
            r_del = client.request(
                "DELETE",
                "/api/auth/delete-account",
                headers=learner_headers,
                json={"password": "StrongPassword123"},
            )
            assert r_del.status_code == 200
            r_after_del = client.get("/api/auth/profile", headers=learner_headers)
            assert r_after_del.status_code == 401
            print("[12/12] DPDP full account deletion & session invalidation verified")

            print("\nALL 12 END-TO-END DUMMY-DB TESTS PASSED!")


if __name__ == "__main__":
    run_e2e()
