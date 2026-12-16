"""
End-to-End Verification Suite for all P0 Fixes (Compliance, Privacy, Pilot Quotas,
Analytics Integrity, Learning Hub Security, Tech-Acronym Spellchecker, Instructor
Feedback Visibility, Blind Export, Paired Uplift Delta, Cost Telemetry & Quiz Balance).
"""

import asyncio
import csv
import io
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ["USE_IN_MEMORY_DB"] = "true"
os.environ["AUTO_START_LOCAL_MONGO"] = "false"
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["INSTRUCTOR_INVITE_CODE"] = "PILOT-INSTR-2026"
os.environ["GEMINI_API_KEY"] = ""
os.environ["OPENROUTER_API_KEY"] = ""
os.environ["HF_API_KEY"] = ""

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402
import config  # noqa: E402
from main import app  # noqa: E402


def _signup_and_verify(client: TestClient, *, name: str, email: str, cohort_id: str, invite_code: str | None = None):
    captured = {}

    async def _fake_send(to_email, otp, purpose="verify"):
        captured["otp"] = otp
        return True

    payload = {
        "name": name,
        "email": email,
        "phone": "9876543210",
        "password": "Password1!",
        "role": "student" if not invite_code else "teacher",
        "cohort_id": cohort_id,
        "age_confirmed_18_plus": True,
        "pilot_consent": True,
    }
    if invite_code:
        payload["instructor_invite_code"] = invite_code

    with patch("routes.auth.send_otp_email", side_effect=_fake_send), patch("routes.auth.INSTRUCTOR_INVITE_CODE", "PILOT-INSTR-2026"):
        r1 = client.post("/api/auth/signup", json=payload)
        assert r1.status_code == 200, f"Signup failed: {r1.status_code} {r1.text}"
        otp = captured["otp"]
        r2 = client.post("/api/auth/verify-otp", json={"email": email, "otp": otp})
        assert r2.status_code == 200, f"Verify failed: {r2.status_code} {r2.text}"
        tok = r2.json()["token"]
        return tok, {"Authorization": f"Bearer {tok}"}


class TestP0FixesEndToEnd(unittest.TestCase):
    def test_1_consent_fail_closed_and_privacy_erasure(self):
        with TestClient(app) as client:
            # Missing consent fields -> 422 (never default=True)
            r_missing = client.post("/api/auth/signup", json={
                "name": "No Consent",
                "email": "noconsent@blr.edu",
                "phone": "9876543210",
                "password": "Password1!",
                "role": "student",
                "cohort_id": "BLR-P0-TEST",
            })
            self.assertEqual(r_missing.status_code, 422)

            # False consent -> 400
            r_false = client.post("/api/auth/signup", json={
                "name": "Under 18",
                "email": "under18@blr.edu",
                "phone": "9876543210",
                "password": "Password1!",
                "role": "student",
                "cohort_id": "BLR-P0-TEST",
                "age_confirmed_18_plus": False,
                "pilot_consent": True,
            })
            self.assertEqual(r_false.status_code, 400)

            # Valid signup -> chat must NOT log to training_data when ALLOW_TRAINING_DATA_COLLECTION=False
            _, headers = _signup_and_verify(
                client, name="Privacy Learner", email="priv@blr.edu", cohort_id="BLR-P0-TEST"
            )
            r_conv = client.post("/api/chat/conversations", headers=headers, json={"title": "Test"})
            self.assertEqual(r_conv.status_code, 200)
            conv_id = r_conv.json().get("conversation_id") or r_conv.json().get("id")
            r_msg = client.post(
                "/api/chat/send",
                headers=headers,
                json={"conversation_id": conv_id, "message": "Why is my API status update weak?"},
            )
            self.assertEqual(r_msg.status_code, 200)

            db = config.get_db()
            td_count = asyncio.run(db.training_data.count_documents({}))
            self.assertEqual(td_count, 0, "Chat must not write to training_data when collection is disabled")

            # Seed a synthetic training_data doc and confirm delete-account erases it
            me = client.get("/api/auth/profile", headers=headers).json()["user"]
            asyncio.run(db.training_data.insert_one({"metadata": {"user_id": me["id"]}, "input": "x"}))
            r_del = client.request("DELETE", "/api/auth/delete-account", headers=headers, json={"password": "Password1!"})
            self.assertEqual(r_del.status_code, 200, r_del.text)
            remaining = asyncio.run(db.training_data.count_documents({"metadata.user_id": me["id"]}))
            self.assertEqual(remaining, 0)

    def test_2_pilot_seat_cap_and_review_quota(self):
        with TestClient(app) as client:
            with patch("routes.auth.PILOT_MAX_SEATS_PER_COHORT", 2):
                _signup_and_verify(client, name="Seat 1", email="s1@blr.edu", cohort_id="CAP-COHORT")
                _signup_and_verify(client, name="Seat 2", email="s2@blr.edu", cohort_id="CAP-COHORT")
                # 3rd learner blocked with 403
                r_cap = client.post("/api/auth/signup", json={
                    "name": "Seat 3",
                    "email": "s3@blr.edu",
                    "phone": "9876543210",
                    "password": "Password1!",
                    "role": "student",
                    "cohort_id": "CAP-COHORT",
                    "age_confirmed_18_plus": True,
                    "pilot_consent": True,
                })
                self.assertEqual(r_cap.status_code, 403)
                # Instructor bypasses learner seat cap
                _signup_and_verify(
                    client,
                    name="Instr Cap",
                    email="instr_cap@blr.edu",
                    cohort_id="CAP-COHORT",
                    invite_code="PILOT-INSTR-2026",
                )

            # Test per-learner review quota (unscored does NOT count, scored DOES count)
            _, headers = _signup_and_verify(client, name="Quota Learner", email="q1@blr.edu", cohort_id="Q-COHORT")
            draft = (
                "Hi team, the checkout API is returning HTTP 500 errors for 15% of coupon requests since 10:15 AM. "
                "Karthik will inspect the Redis cache and database logs by 12:30 PM IST. "
                "I will share the root-cause update and next action before 1:00 PM IST today."
            )
            fake_eval = AsyncMock(return_value={
                "review_status": "scored",
                "overall_score": 8.0,
                "rubric_scores": {"purpose": 8, "accuracy": 8, "clarity": 8, "tone": 8, "next_action": 8},
                "criterion_feedback": {},
                "rubric_version": "pl_v1.0",
                "model_name": "gemini-3.1-flash-lite",
                "provider": "gemini",
                "fallback_used": False,
                "token_usage": {"input_tokens": 1800, "output_tokens": 700, "latency_ms": 420},
            })
            with patch("routes.practice.PILOT_MAX_REVIEWS_PER_LEARNER", 2):
                # Unscored submission (no LLM key) should NOT consume quota
                r_unscored = client.post("/api/practice/submit", headers=headers, json={"task_id": "PL1_A", "text": draft})
                self.assertEqual(r_unscored.status_code, 200)
                self.assertEqual(r_unscored.json()["review_status"], "unscored")

                with patch("routes.practice.evaluate_placement_submission", fake_eval):
                    r_ok1 = client.post("/api/practice/submit", headers=headers, json={"task_id": "PL2", "text": draft})
                    self.assertEqual(r_ok1.status_code, 200)
                    r_ok2 = client.post("/api/practice/submit", headers=headers, json={"task_id": "PL3", "text": draft})
                    self.assertEqual(r_ok2.status_code, 200)
                    # 3rd scored attempt must return 429
                    r_429 = client.post("/api/practice/submit", headers=headers, json={"task_id": "PL4", "text": draft})
                    self.assertEqual(r_429.status_code, 429)

    def test_3_learning_security_analytics_integrity_and_tech_whitelist(self):
        with TestClient(app) as client:
            _, headers = _signup_and_verify(client, name="Aarav QA", email="aarav_p0@blr.edu", cohort_id="QA-COHORT")

            # Tech acronym spellcheck whitelist ("api", "etl", "sftp", "uat", "sla")
            r_chk = client.post(
                "/api/practice/check",
                headers=headers,
                json={"task_id": "PL2", "text": "The ETL pipeline and SFTP API failed during UAT before the SLA deadline."},
            )
            self.assertEqual(r_chk.status_code, 200)
            flagged_words = {e.get("original", "").lower() for e in r_chk.json().get("errors", [])}
            for acronym in ("api", "etl", "sftp", "uat", "sla"):
                self.assertNotIn(acronym, flagged_words, f"Tech acronym '{acronym}' should not be flagged")

            # GET /levels/1 strips answer keys AND does NOT pollute learning_progress
            r_l1 = client.get("/api/learning/levels/1", headers=headers)
            self.assertEqual(r_l1.status_code, 200)
            self.assertEqual(r_l1.json()["progress"]["status"], "available")
            for q in r_l1.json()["quiz"]["questions"]:
                self.assertNotIn("correct", q)
                self.assertNotIn("explanation", q)

            # Locked level 6 rejected on GET and POST
            self.assertEqual(client.get("/api/learning/levels/6", headers=headers).status_code, 403)
            self.assertEqual(client.post("/api/learning/lesson/6/complete", headers=headers).status_code, 403)

            # Complete Level 1: fail quiz first (0/10), then pass quiz (10/10), then submit assignment
            self.assertEqual(client.post("/api/learning/lesson/1/complete", headers=headers).status_code, 200)
            quiz1 = json.loads((BACKEND_DIR / "data/quizzes/quiz_01.json").read_text(encoding="utf-8"))["questions"]
            wrong_ans = [{"question_id": q["id"], "selected": (q["correct"] + 1) % 4} for q in quiz1]
            right_ans = [{"question_id": q["id"], "selected": q["correct"]} for q in quiz1]

            r_q_fail = client.post("/api/learning/quiz/1", headers=headers, json={"answers": wrong_ans})
            self.assertEqual(r_q_fail.status_code, 200)
            self.assertFalse(r_q_fail.json()["passed"])

            r_q_pass = client.post("/api/learning/quiz/1", headers=headers, json={"answers": right_ans})
            self.assertEqual(r_q_pass.status_code, 200)
            self.assertTrue(r_q_pass.json()["passed"])

            r_asgn = client.post(
                "/api/learning/assignment/1",
                headers=headers,
                json={"text": "I definitely hope to receive the hotel accommodation confirmation before tomorrow evening."},
            )
            self.assertEqual(r_asgn.status_code, 200)

            # Submit 1 unscored practice + 1 scored practice (8.0)
            draft = (
                "Hi team, the port shipment feed is missing two terminals ahead of the 4:00 PM refresh. "
                "Priya from Data Engineering will verify the ETL job by 3:15 PM IST. "
                "I will send a confirmed status update before 3:45 PM IST."
            )
            client.post("/api/practice/submit", headers=headers, json={"task_id": "PL1_A", "text": draft})
            fake_eval = AsyncMock(return_value={
                "review_status": "scored",
                "overall_score": 8.0,
                "rubric_scores": {"purpose": 8, "accuracy": 8, "clarity": 8, "tone": 8, "next_action": 8},
                "criterion_feedback": {},
                "rubric_version": "pl_v1.0",
                "model_name": "gemini-3.1-flash-lite",
                "provider": "gemini",
                "fallback_used": False,
                "token_usage": {"input_tokens": 1800, "output_tokens": 700, "latency_ms": 380},
            })
            with patch("routes.practice.evaluate_placement_submission", fake_eval):
                client.post("/api/practice/submit", headers=headers, json={"task_id": "PL2", "text": draft})

            # Verify Analytics Dashboard & Overview integrity
            dash = client.get("/api/analytics/dashboard", headers=headers).json()
            activity_texts = [a["text"] for a in dash["todays_activity"]]
            self.assertTrue(any("Pending review" in t for t in activity_texts), f"Expected Pending review in {activity_texts}")
            self.assertFalse(any("Score 0/10" in t for t in activity_texts), f"Unscored leaked as 0/10: {activity_texts}")
            self.assertGreater(dash["stats"]["time_today"]["total"], 0)
            self.assertLess(dash["stats"]["time_today"]["total"], 60)

            ov = client.get("/api/analytics/overview?period=weekly", headers=headers).json()
            self.assertEqual(ov["practice_performance"]["stats"]["avg_score"], 8.0)
            self.assertEqual(ov["practice_performance"]["stats"]["unscored_count"], 1)
            self.assertEqual(ov["overview_cards"]["avg_practice_score"], 8.0)
            self.assertGreater(ov["time_activity"]["distribution"]["total_minutes"], 0)
            # Quiz performance must show best score (100.0%), not first failed attempt (0.0%)
            l1_quiz = next(q for q in ov["learning_progress"]["quiz_performance"] if q["level"] == "L1")
            self.assertEqual(l1_quiz["score_percentage"], 100.0)

    def test_4_instructor_feedback_blind_export_paired_delta_and_cost_telemetry(self):
        with TestClient(app) as client:
            _, instr_h = _signup_and_verify(
                client,
                name="Dr. Kavitha",
                email="kavitha_p0@blr.edu",
                cohort_id="BLR-PAIR-2026",
                invite_code="PILOT-INSTR-2026",
            )
            _, l1_h = _signup_and_verify(client, name="Ananya", email="ananya_p0@blr.edu", cohort_id="BLR-PAIR-2026")
            _, l2_h = _signup_and_verify(client, name="Karthik", email="karthik_p0@blr.edu", cohort_id="BLR-PAIR-2026")

            draft = (
                "Hi team, two port feeds are missing before the 4:00 PM dashboard refresh. "
                "Data Engineering (Rohan) will verify the ingestion pipeline by 3:15 PM IST. "
                "I will circulate the verified update by 3:45 PM IST."
            )

            # Instructor submits a demo draft -> must NOT leak into learner queue/CSV
            client.post("/api/practice/submit", headers=instr_h, json={"task_id": "PL1_A", "text": draft})

            # Ananya completes BOTH PL1_A (6.0) and PL1_B (8.5) -> paired uplift = +2.5
            eval_a = AsyncMock(return_value={
                "review_status": "scored", "overall_score": 6.0,
                "rubric_scores": {"purpose": 6, "accuracy": 6, "clarity": 6, "tone": 6, "next_action": 6},
                "criterion_feedback": {}, "rubric_version": "pl_v1.0",
                "model_name": "gemini-3.1-flash-lite", "provider": "gemini", "fallback_used": False,
                "token_usage": {"input_tokens": 1800, "output_tokens": 700, "latency_ms": 300},
            })
            eval_b = AsyncMock(return_value={
                "review_status": "scored", "overall_score": 8.5,
                "rubric_scores": {"purpose": 9, "accuracy": 8, "clarity": 9, "tone": 8, "next_action": 8.5},
                "criterion_feedback": {}, "rubric_version": "pl_v1.0",
                "model_name": "gemini-3.1-flash-lite", "provider": "gemini", "fallback_used": False,
                "token_usage": {"input_tokens": 2400, "output_tokens": 900, "latency_ms": 400},
            })
            with patch("routes.practice.evaluate_placement_submission", eval_a):
                client.post("/api/practice/submit", headers=l1_h, json={"task_id": "PL1_A", "text": draft})
            client.post("/api/instructor/transfer-release", headers=instr_h, json={"release_all": True})
            with patch("routes.practice.evaluate_placement_submission", eval_b):
                client.post("/api/practice/submit", headers=l1_h, json={"task_id": "PL1_B", "text": draft})

            # Karthik submits unscored PL1_A -> instructor overrides with comment
            r_k = client.post("/api/practice/submit", headers=l2_h, json={"task_id": "PL1_A", "text": draft})
            sub_id = r_k.json()["practice_id"]

            r_ov = client.post(
                f"/api/instructor/submissions/{sub_id}/override",
                headers=instr_h,
                json={
                    "overall_score": 7.0,
                    "rubric_scores": {"purpose": 7, "accuracy": 7, "clarity": 7, "tone": 7, "next_action": 7},
                    "override_reason": "Manual calibration review",
                    "instructor_comment": "Clear owner and ETA; tighten your opening sentence.",
                },
            )
            self.assertEqual(r_ov.status_code, 200, r_ov.text)

            # Learner sees instructor feedback in BOTH /templates/{task_id} and /history
            tpl = client.get("/api/practice/templates/PL1_A", headers=l2_h).json()
            self.assertEqual(
                tpl["history"][0]["instructor_override"]["comment"],
                "Clear owner and ETA; tighten your opening sentence.",
            )
            hist = client.get("/api/practice/history", headers=l2_h).json()
            self.assertEqual(hist["history"][0]["instructor_override"]["override_reason"], "Manual calibration review")

            # Cohort summary has paired delta (+2.5 for Ananya only) & INR cost telemetry
            summary = client.get("/api/instructor/cohort-summary", headers=instr_h).json()
            self.assertEqual(summary["paired_learners_count"], 1)
            self.assertEqual(summary["paired_baseline_avg"], 6.0)
            self.assertEqual(summary["paired_transfer_avg"], 8.5)
            self.assertEqual(summary["paired_uplift_delta"], 2.5)
            self.assertEqual(summary["cost_telemetry"]["evaluated_count"], 2)
            self.assertGreater(summary["cost_telemetry"]["median_cost_inr"], 0)
            self.assertGreaterEqual(summary["cost_telemetry"]["p95_cost_inr"], summary["cost_telemetry"]["median_cost_inr"])

            # Blind queue masks names & emails and excludes instructor's own demo draft
            q_blind = client.get("/api/instructor/unscored-queue?include_scored=true&blind=true", headers=instr_h).json()
            self.assertEqual(q_blind["count"], 3)  # 2 Ananya + 1 Karthik (0 instructor)
            for item in q_blind["queue"]:
                self.assertTrue(item["learner_name"].startswith("Learner #"))
                self.assertEqual(item["learner_email"], "redacted")

            # Blind CSV has new columns and redacted PII
            r_csv = client.get("/api/instructor/export.csv?blind=true", headers=instr_h)
            self.assertEqual(r_csv.status_code, 200)
            rows = list(csv.DictReader(io.StringIO(r_csv.text)))
            self.assertEqual(len(rows), 3)
            self.assertIn("instructor_comment", rows[0])
            self.assertIn("overridden_by", rows[0])
            self.assertIn("overridden_at", rows[0])
            self.assertTrue(all(r["learner_email"] == "redacted" for r in rows))
            self.assertTrue(any("Clear owner and ETA" in r["instructor_comment"] for r in rows))

    def test_5_quiz_levels_6_to_30_balanced_answer_keys(self):
        counts = {0: 0, 1: 0, 2: 0, 3: 0}
        for lvl in range(6, 31):
            data = json.loads((BACKEND_DIR / f"data/quizzes/quiz_{lvl:02d}.json").read_text(encoding="utf-8"))
            lvl_counts = {0: 0, 1: 0, 2: 0, 3: 0}
            for q in data["questions"]:
                counts[q["correct"]] += 1
                lvl_counts[q["correct"]] += 1
            # No single quiz can have >4 of the same answer index
            self.assertLessEqual(max(lvl_counts.values()), 4, f"Quiz {lvl} skewed: {lvl_counts}")
        for idx, c in counts.items():
            self.assertGreaterEqual(c, 55, f"Index {idx} underrepresented: {counts}")
            self.assertLessEqual(c, 70, f"Index {idx} overrepresented: {counts}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
