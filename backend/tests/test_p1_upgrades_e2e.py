"""
End-to-end verification tests for P1 Upgrades (Track A + Track B):
1. Bulk Roster Import (CSV + JSON, deduplication, cohort seat cap enforcement)
2. Quiet In-App Nudge (cohort-scoped, 24h cooldown returning HTTP 429, notification delivery)
3. Calibration Samples (PL1_A + PL2..PL6 coverage & ?task_id= filtering)
4. Second Matched Unaided Baseline/Transfer Pair (PL7_A / PL7_B) rolling into paired uplift
5. Retention policy exposure (retention_policy_days in cohort-summary)
6. Curriculum Depth Enrichment (L12, L13, L24, L26 >= 600 words + assignment.total_points across all 30 levels + placement_lab_v1 in practice_templates.json)
"""

import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["USE_IN_MEMORY_DB"] = "true"
os.environ["AUTO_START_LOCAL_MONGO"] = "false"
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["ALLOW_OTP_DEV_FALLBACK"] = "true"

from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402
import routes.auth as auth_routes  # noqa: E402
import routes.instructor as inst_routes  # noqa: E402
import routes.practice as practice_routes  # noqa: E402

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


class TestP1UpgradesE2E(unittest.TestCase):
    def setUp(self):
        self.client_cm = TestClient(app)
        self.client = self.client_cm.__enter__()

    def tearDown(self):
        self.client_cm.__exit__(None, None, None)

    def _register_and_login(self, name, email, password, role="student", cohort_id="p1-cohort", app_role="learner", invite_code=None):
        payload = {
            "name": name,
            "email": email,
            "password": password,
            "role": role,
            "cohort_id": cohort_id,
            "app_role": app_role,
            "age_confirmed_18_plus": True,
            "pilot_consent": True,
        }
        if invite_code:
            payload["instructor_invite_code"] = invite_code

        captured_otp = {}
        async def fake_send_otp(to_email, otp_code, purpose="signup"):
            captured_otp["code"] = otp_code
            return True

        with patch.object(auth_routes, "INSTRUCTOR_INVITE_CODE", "PILOT-ADMIN-KEY"), \
             patch.object(auth_routes, "send_otp_email", side_effect=fake_send_otp):
            reg = self.client.post("/api/auth/signup", json=payload)
        self.assertEqual(reg.status_code, 200, f"Signup failed: {reg.text}")
        ver = self.client.post("/api/auth/verify-otp", json={"email": email, "otp": captured_otp["code"]})
        self.assertEqual(ver.status_code, 200, f"Verify failed: {ver.text}")
        token = ver.json()["token"]
        return {"Authorization": f"Bearer {token}"}, ver.json()["user"]

    def test_1_bulk_roster_import_dedupe_and_seat_cap(self):
        inst_hdrs, _ = self._register_and_login(
            "Trainer P1", "trainer.p1@test.edu", "SecurePass1!",
            cohort_id="p1-roster", app_role="instructor", invite_code="PILOT-ADMIN-KEY",
        )
        csv_body = (
            "Name,Email\n"
            "Aarav Sharma,aarav.p1@test.edu\n"
            "Diya Nair,diya.p1@test.edu\n"
            "Duplicate Diya,diya.p1@test.edu\n"
            "Third Learner,third.p1@test.edu\n"
        )
        with patch.object(inst_routes, "PILOT_MAX_SEATS_PER_COHORT", 2):
            res = self.client.post(
                "/api/instructor/roster/import",
                headers=inst_hdrs,
                json={"csv_text": csv_body},
            )
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["imported_count"], 2)
        self.assertEqual(body["seat_limit"], 2)
        self.assertEqual(body["seats_used"], 2)
        reasons = {s["reason"] for s in body["skipped"]}
        self.assertIn("duplicate_in_payload", reasons)
        self.assertIn("cohort_seat_cap_reached", reasons)

        # Re-importing same learner skips as already_exists
        res2 = self.client.post(
            "/api/instructor/roster/import",
            headers=inst_hdrs,
            json={"learners": [{"name": "Aarav Again", "email": "aarav.p1@test.edu"}]},
        )
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(res2.json()["imported_count"], 0)
        self.assertEqual(res2.json()["skipped"][0]["reason"], "already_exists")

    def test_2_quiet_nudge_cooldown_and_cohort_isolation(self):
        inst_hdrs, _ = self._register_and_login(
            "Trainer Nudge", "trainer.nudge@test.edu", "SecurePass1!",
            cohort_id="p1-nudge-a", app_role="instructor", invite_code="PILOT-ADMIN-KEY",
        )
        learner_hdrs, learner_user = self._register_and_login(
            "Learner A", "learner.nudge.a@test.edu", "SecurePass1!",
            cohort_id="p1-nudge-a",
        )
        _, other_user = self._register_and_login(
            "Learner B", "learner.nudge.b@test.edu", "SecurePass1!",
            cohort_id="p1-nudge-b",
        )

        # Cross-cohort nudge must be rejected (403)
        r_cross = self.client.post(
            f"/api/instructor/interventions/{other_user['id']}/nudge",
            headers=inst_hdrs,
            json={},
        )
        self.assertEqual(r_cross.status_code, 403)

        # First nudge succeeds (200)
        r1 = self.client.post(
            f"/api/instructor/interventions/{learner_user['id']}/nudge",
            headers=inst_hdrs,
            json={"message": "Please complete your Draft 2 revision before Friday."},
        )
        self.assertEqual(r1.status_code, 200, r1.text)
        self.assertEqual(r1.json()["status"], "sent")
        self.assertEqual(r1.json()["cooldown_hours"], 24)

        # Second nudge within 24h returns 429
        r2 = self.client.post(
            f"/api/instructor/interventions/{learner_user['id']}/nudge",
            headers=inst_hdrs,
            json={},
        )
        self.assertEqual(r2.status_code, 429)

        # Learner sees the notification
        notifs = self.client.get("/api/notifications", headers=learner_hdrs)
        self.assertEqual(notifs.status_code, 200)
        items = notifs.json().get("notifications", [])
        self.assertTrue(any(n.get("type") == "pilot_nudge" for n in items))

    def test_3_calibration_samples_pl2_to_pl6_and_filter(self):
        inst_hdrs, _ = self._register_and_login(
            "Trainer Cal", "trainer.cal@test.edu", "SecurePass1!",
            cohort_id="p1-cal", app_role="instructor", invite_code="PILOT-ADMIN-KEY",
        )
        all_res = self.client.get("/api/instructor/calibration-samples", headers=inst_hdrs)
        self.assertEqual(all_res.status_code, 200)
        samples = all_res.json()["samples"]
        task_ids = {s["task_id"] for s in samples}
        for tid in ("PL1_A", "PL2", "PL3", "PL4", "PL5", "PL6"):
            self.assertIn(tid, task_ids)

        pl3_res = self.client.get("/api/instructor/calibration-samples?task_id=PL3", headers=inst_hdrs)
        self.assertEqual(pl3_res.status_code, 200)
        pl3_samples = pl3_res.json()["samples"]
        self.assertEqual(len(pl3_samples), 2)
        self.assertTrue(all(s["task_id"] == "PL3" for s in pl3_samples))

    def test_4_pl7_pair_rolls_into_paired_uplift_and_retention_exposed(self):
        inst_hdrs, _ = self._register_and_login(
            "Trainer PL7", "trainer.pl7@test.edu", "SecurePass1!",
            cohort_id="p1-pl7", app_role="instructor", invite_code="PILOT-ADMIN-KEY",
        )
        learner_hdrs, _ = self._register_and_login(
            "Learner PL7", "learner.pl7@test.edu", "SecurePass1!",
            cohort_id="p1-pl7",
        )

        # Verify PL7_A and PL7_B exist in placement templates
        t_res = self.client.get("/api/practice/templates?track=placement_lab", headers=learner_hdrs)
        self.assertEqual(t_res.status_code, 200)
        tids = {t["task_id"] for t in t_res.json().get("templates", [])}
        self.assertIn("PL7_A", tids)
        self.assertIn("PL7_B", tids)

        # Mock evaluator to score PL7_A at 6.0 and PL7_B at 8.4 (+2.4 uplift)
        async def fake_eval(*args, **kwargs):
            tpl = kwargs.get("template") or (args[0] if args and isinstance(args[0], dict) else {})
            tid = tpl.get("task_id")
            sc = 6.0 if tid == "PL7_A" else 8.4
            return {
                "overall_score": sc,
                "rubric_scores": {d: sc for d in ("purpose", "accuracy", "clarity", "tone", "next_action")},
                "criterion_feedback": {d: {"score": sc, "feedback": "Verified.", "evidence_quote": ""} for d in ("purpose", "accuracy", "clarity", "tone", "next_action")},
                "top_fixes": [],
                "strengths": ["Clear structure"],
                "review_status": "scored",
                "rubric_version": "pl_v1.0",
                "model_name": "test-mock",
                "token_usage": {"input_tokens": 500, "output_tokens": 250},
            }

        with patch.object(practice_routes, "evaluate_placement_submission", side_effect=fake_eval):
            r_a = self.client.post(
                "/api/practice/submit",
                headers=learner_hdrs,
                json={
                    "task_id": "PL7_A",
                    "text": "Hi Deepa, 38 paid UPI orders are stuck since 11:20 AM IST. No double charges occurred. Ananya is checking Redis and will update by 12:00 PM IST. Fix ETA is unknown; next update at 12:15 PM IST.",
                    "mode": "unaided",
                    "attempt_stage": "draft",
                },
            )
            self.assertEqual(r_a.status_code, 200, r_a.text)
            rel = self.client.post("/api/instructor/transfer-release", headers=inst_hdrs, json={"task_ids": ["PL7_B"]})
            self.assertEqual(rel.status_code, 200, rel.text)
            r_b = self.client.post(
                "/api/practice/submit",
                headers=learner_hdrs,
                json={
                    "task_id": "PL7_B",
                    "text": "Hi Karthik, after v4.8.1 at 2:00 PM IST, ~120 Android 13 sessions hit premature JWT logouts; iOS and Web are unaffected. Sneha is auditing key rotation logs by 3:00 PM IST. Rollback decision pending; go/no-go at 3:15 PM IST.",
                    "mode": "unaided",
                    "attempt_stage": "draft",
                },
            )
            self.assertEqual(r_b.status_code, 200, r_b.text)

        summary = self.client.get("/api/instructor/cohort-summary", headers=inst_hdrs).json()
        self.assertEqual(summary["paired_learners_count"], 1)
        self.assertEqual(summary["paired_baseline_avg"], 6.0)
        self.assertEqual(summary["paired_transfer_avg"], 8.4)
        self.assertEqual(summary["paired_uplift_delta"], 2.4)
        self.assertIn("retention_policy_days", summary)

    def test_5_curriculum_depth_and_rubric_alignment(self):
        # 1. Enriched lessons 12, 13, 24, 26 all have >= 4 sections and >= 600 words
        def count_words(obj):
            if isinstance(obj, str):
                return len(obj.split())
            if isinstance(obj, list):
                return sum(count_words(x) for x in obj)
            if isinstance(obj, dict):
                return sum(count_words(v) for k, v in obj.items() if k not in ("id", "emoji", "topic", "category"))
            return 0

        for lv in (12, 13, 24, 26):
            data = json.loads((DATA_DIR / "lessons" / f"level_{lv:02d}.json").read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(data.get("sections", [])), 4, f"level_{lv:02d} should have >=4 sections")
            self.assertGreaterEqual(count_words(data), 600, f"level_{lv:02d} should have >=600 words")

        # 2. All 30 lessons have assignment.total_points
        for lv in range(1, 31):
            data = json.loads((DATA_DIR / "lessons" / f"level_{lv:02d}.json").read_text(encoding="utf-8"))
            asgn = data.get("assignment", {})
            self.assertIn("total_points", asgn, f"level_{lv:02d} missing assignment.total_points")
            self.assertGreater(asgn["total_points"], 0)

        # 3. practice_templates.json has placement_lab_v1 criteria
        pt = json.loads((DATA_DIR / "practice_templates.json").read_text(encoding="utf-8"))
        self.assertIn("placement_lab_v1", pt.get("evaluation_criteria", {}))
        pl_crit = pt["evaluation_criteria"]["placement_lab_v1"]
        for d in ("purpose", "accuracy", "clarity", "tone", "next_action"):
            self.assertIn(d, pl_crit)

    def test_6_p2_pdf_strict_l2_lock_non_spoiler_hints_and_l1_l5_quizzes(self):
        inst_hdrs, _ = self._register_and_login(
            "Trainer PDF", "trainer.pdf@test.edu", "SecurePass1!",
            cohort_id="p2-pdf", app_role="instructor", invite_code="PILOT-ADMIN-KEY",
        )
        learner_hdrs, _ = self._register_and_login(
            "Learner P2", "learner.p2@test.edu", "SecurePass1!",
            cohort_id="p2-pdf",
        )

        # 1. Strict Level 2 lock for fresh Level 1 learner
        r_l2 = self.client.get("/api/learning/levels/2", headers=learner_hdrs)
        self.assertEqual(r_l2.status_code, 403, f"Expected 403 for Level 2 before L1 complete, got {r_l2.status_code}")

        # 2. Lesson completion syncs daily_stats (lessons_completed=1, credits=10)
        r_lc = self.client.post("/api/learning/lesson/1/complete", headers=learner_hdrs)
        self.assertEqual(r_lc.status_code, 200)
        self.assertEqual(r_lc.json()["credits_earned"], 10)
        dash = self.client.get("/api/analytics/dashboard", headers=learner_hdrs).json()
        stats_obj = dash.get("stats", dash)
        self.assertGreaterEqual(stats_obj["time_today"]["learning"], 4.0)
        self.assertEqual(stats_obj["credits"]["total"], 10)

        # 3. Hints-Only strips SymSpell "Did you mean" spoilers
        chk = self.client.post(
            "/api/practice/check",
            headers=learner_hdrs,
            json={"task_id": "PL2", "text": "We deployd the FastAPI microservice for UPI checkout on MongoDB and GitHub."},
        )
        self.assertEqual(chk.status_code, 200)
        errs = chk.json().get("errors", [])
        for e in errs:
            self.assertNotIn("did you mean", (e.get("hint") or "").lower())
            self.assertNotIn((e.get("word") or "").lower(), {"fastapi", "upi", "mongodb", "github", "microservice"})

        # 4. Aligned 19 calibration samples covering all 9 Placement Lab tasks
        cal = self.client.get("/api/instructor/calibration-samples", headers=inst_hdrs).json()
        self.assertEqual(len(cal["samples"]), 19)
        tids = {s["task_id"] for s in cal["samples"]}
        for expected in ("PL1_A", "PL1_B", "PL2", "PL3", "PL4", "PL5", "PL6", "PL7_A", "PL7_B"):
            self.assertIn(expected, tids)

        # 5. One-click Outcome PDF (normal + blind) returns valid %PDF bytes
        pdf_std = self.client.get("/api/instructor/export.pdf", headers=inst_hdrs)
        self.assertEqual(pdf_std.status_code, 200)
        self.assertEqual(pdf_std.headers.get("content-type"), "application/pdf")
        self.assertTrue(pdf_std.content.startswith(b"%PDF"))

        pdf_blind = self.client.get("/api/instructor/export.pdf?blind=true", headers=inst_hdrs)
        self.assertEqual(pdf_blind.status_code, 200)
        self.assertTrue(pdf_blind.content.startswith(b"%PDF"))

        # 6. Levels 1-5 quizzes balanced (each option A/B/C/D between 11 and 14 out of 50)
        dist = {0: 0, 1: 0, 2: 0, 3: 0}
        for lv in range(1, 6):
            q = json.loads((DATA_DIR / "quizzes" / f"quiz_{lv:02d}.json").read_text(encoding="utf-8"))
            for item in q["questions"]:
                dist[item["correct"]] += 1
        for k, v in dist.items():
            self.assertGreaterEqual(v, 11, f"L1-5 quiz key {k} skewed: {dist}")
            self.assertLessEqual(v, 14, f"L1-5 quiz key {k} skewed: {dist}")


if __name__ == "__main__":
    unittest.main()
