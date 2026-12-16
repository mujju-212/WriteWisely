"""
E2E tests for P2 Pilot Differentiators (Tracks 1, 2, 3, and 5):
- Track 1: Keystroke / Paste Originality Telemetry (practice submit -> queue -> interventions -> CSV -> PDF)
- Track 2: Diagnostic -> Adaptive Recommended Drills + Stuck Learner Alerts
- Track 3: Bulk-Import Welcome Email + Setup OTP + First-Login DPDP Consent + Optional Email Nudge
- Track 5: reportlab>=4.0.0 declared in backend/requirements.txt
"""

import csv
import io
import os
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ["USE_IN_MEMORY_DB"] = "true"
os.environ["AUTO_START_LOCAL_MONGO"] = "false"
os.environ["RATE_LIMIT_ENABLED"] = "false"

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402
from config import get_db  # noqa: E402
from main import app  # noqa: E402


async def _fake_eval_low(*args, **kwargs):
    return {
        "review_status": "scored",
        "overall_score": 5.0,
        "rubric_version": "placement_v1",
        "model_name": "gemini-2.5-flash-lite",
        "provider": "gemini",
        "category_scores": {
            "purpose": 6.0,
            "accuracy": 5.5,
            "clarity": 4.0,
            "tone": 5.0,
            "next_action": 4.5,
        },
        "rubric_scores": {
            "purpose": 6.0,
            "accuracy": 5.5,
            "clarity": 4.0,
            "tone": 5.0,
            "next_action": 4.5,
        },
        "criterion_feedback": {
            "clarity": {
                "score": 4.0,
                "note": "Passive phrasing obscures ownership.",
                "evidence_quote": "The issue will be looked into soon.",
            }
        },
        "evidence_quotes": {"clarity": "The issue will be looked into soon."},
        "errors": [],
        "improved_version": "",
        "strengths": ["Polite opening"],
        "areas_to_improve": ["Use active voice and concrete ETA."],
        "fallback_used": False,
    }


class TestP2DifferentiatorsE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client_cm = TestClient(app)
        cls.client = cls.client_cm.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client_cm.__exit__(None, None, None)

    def _signup_and_login(self, name, email, password, role="learner", cohort_id="p2-cohort"):
        captured_otp = {}

        async def _capture_otp(to_email, otp, purpose="verify"):
            captured_otp["otp"] = otp
            return True

        with patch("routes.auth.INSTRUCTOR_INVITE_CODE", "PILOT-TRAINER-2026"), patch(
            "routes.auth.send_otp_email", side_effect=_capture_otp
        ):
            payload = {
                "name": name,
                "email": email,
                "password": password,
                "age_confirmed_18_plus": True,
                "pilot_consent": True,
                "cohort_id": cohort_id,
            }
            if role == "instructor":
                payload["app_role"] = "instructor"
                payload["instructor_invite_code"] = "PILOT-TRAINER-2026"
            r = self.client.post("/api/auth/signup", json=payload)
            self.assertEqual(r.status_code, 200, r.text)

            vr = self.client.post(
                "/api/auth/verify-otp",
                json={"email": email, "otp": captured_otp["otp"]},
            )
            self.assertEqual(vr.status_code, 200, vr.text)
            data = vr.json()
            return data["token"], data["user"]

    def test_01_packaging_requirements_has_reportlab(self):
        req_text = (BACKEND_DIR / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn("reportlab", req_text.lower())

    def test_02_originality_telemetry_end_to_end(self):
        trainer_tok, _ = self._signup_and_login(
            "Trainer Orig", "trainer.orig@hkbk.edu.in", "StrongPass!1", role="instructor", cohort_id="orig-cohort"
        )
        learner_tok, _ = self._signup_and_login(
            "Learner Orig", "learner.orig@hkbk.edu.in", "StrongPass!1", role="learner", cohort_id="orig-cohort"
        )
        l_hdr = {"Authorization": f"Bearer {learner_tok}"}
        t_hdr = {"Authorization": f"Bearer {trainer_tok}"}

        with patch("routes.practice.evaluate_placement_submission", side_effect=_fake_eval_low):
            sub = self.client.post(
                "/api/practice/submit",
                headers=l_hdr,
                json={
                    "task_id": "PL1_A",
                    "text": "Hi Team, The issue will be looked into soon. We are checking the API timeout in staging and will share an update shortly.",
                    "mode": "unaided",
                    "attempt_number": 1,
                    "attempt_stage": "draft",
                    "originality_telemetry": {
                        "paste_count": 2,
                        "large_paste_count": 1,
                        "pasted_chars": 250,
                        "typed_chars": 100,
                        "typed_ratio_pct": 99.0,  # intentionally spoofed; server must recompute 28.6
                        "active_typing_seconds": 95,
                        "tab_blur_count": 3,
                    },
                },
            )
        self.assertEqual(sub.status_code, 200, sub.text)
        body = sub.json()
        tel = body.get("originality_telemetry")
        self.assertIsNotNone(tel)
        self.assertEqual(tel["typed_ratio_pct"], 28.6)
        self.assertTrue(tel["flagged"])
        self.assertEqual(tel["large_paste_count"], 1)

        # Queue exposes originality_telemetry
        q = self.client.get("/api/instructor/unscored-queue?cohort_id=orig-cohort&include_scored=true", headers=t_hdr)
        self.assertEqual(q.status_code, 200, q.text)
        q_items = q.json()["queue"]
        self.assertTrue(any((i.get("originality_telemetry") or {}).get("flagged") for i in q_items))

        # Interventions flags originality signal
        iv = self.client.get("/api/instructor/interventions?cohort_id=orig-cohort", headers=t_hdr)
        self.assertEqual(iv.status_code, 200, iv.text)
        rows = iv.json()["interventions"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["originality_flagged_count"], 1)
        self.assertTrue(any("Originality signal" in f for f in rows[0]["flags"]))

        # CSV includes originality columns
        csv_res = self.client.get("/api/instructor/export.csv?cohort_id=orig-cohort", headers=t_hdr)
        self.assertEqual(csv_res.status_code, 200, csv_res.text)
        reader = list(csv.DictReader(io.StringIO(csv_res.text)))
        self.assertEqual(len(reader), 1)
        self.assertEqual(reader[0]["orig_typed_ratio_pct"], "28.6")
        self.assertEqual(reader[0]["orig_flagged"], "yes")

        # PDF generates cleanly
        pdf_res = self.client.get("/api/instructor/export.pdf?cohort_id=orig-cohort", headers=t_hdr)
        self.assertEqual(pdf_res.status_code, 200)
        self.assertTrue(pdf_res.content.startswith(b"%PDF-"))

    def test_03_recommended_drills_and_stuck_learner_alerts(self):
        trainer_tok, _ = self._signup_and_login(
            "Trainer Drills", "trainer.drills@hkbk.edu.in", "StrongPass!1", role="instructor", cohort_id="drill-cohort"
        )
        learner_tok, learner = self._signup_and_login(
            "Learner Drills", "learner.drills@hkbk.edu.in", "StrongPass!1", role="learner", cohort_id="drill-cohort"
        )
        l_hdr = {"Authorization": f"Bearer {learner_tok}"}
        t_hdr = {"Authorization": f"Bearer {trainer_tok}"}

        # Submit 3 low-scoring drafts (< 6.0) to trigger both recommended drills and stuck alert
        with patch("routes.practice.evaluate_placement_submission", side_effect=_fake_eval_low):
            for idx in range(1, 4):
                r = self.client.post(
                    "/api/practice/submit",
                    headers=l_hdr,
                    json={
                        "task_id": "PL2",
                        "text": f"Attempt {idx}: The issue will be looked into soon by the team when possible.",
                        "mode": "hints_only",
                        "attempt_number": idx,
                        "attempt_stage": "draft" if idx == 1 else "revision",
                    },
                )
                self.assertEqual(r.status_code, 200, r.text)

        # Seed a recurring spelling error pattern
        db = get_db()
        import asyncio
        asyncio.get_event_loop().run_until_complete(
            db.error_patterns.insert_one({
                "user_id": learner["id"],
                "error_type": "spelling",
                "frequency": 6,
                "last_seen": datetime.utcnow(),
            })
        )

        # Verify GET /api/learning/recommended-drills
        drills_res = self.client.get("/api/learning/recommended-drills?limit=5", headers=l_hdr)
        self.assertEqual(drills_res.status_code, 200, drills_res.text)
        drills = drills_res.json()["drills"]
        self.assertGreaterEqual(len(drills), 3)
        level_ids = [d["level_id"] for d in drills]
        self.assertIn(13, level_ids)  # clarity -> Level 13
        self.assertIn(1, level_ids)   # spelling error_pattern -> Level 1
        self.assertTrue(all("reason" in d and "source" in d and "unlocked" in d for d in drills))

        # Verify Stuck (3+ low attempts) flag in Instructor Interventions
        iv = self.client.get("/api/instructor/interventions?cohort_id=drill-cohort", headers=t_hdr)
        self.assertEqual(iv.status_code, 200, iv.text)
        rows = iv.json()["interventions"]
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["needs_attention"])
        self.assertIn("Stuck (3+ low attempts)", rows[0]["flags"])

    def test_04_bulk_import_welcome_email_first_login_consent_and_email_nudge(self):
        trainer_tok, _ = self._signup_and_login(
            "Trainer Onboard", "trainer.onb@hkbk.edu.in", "StrongPass!1", role="instructor", cohort_id="onb-cohort"
        )
        t_hdr = {"Authorization": f"Bearer {trainer_tok}"}

        captured = {}

        async def _fake_welcome(to_email, name, cohort_id, setup_otp):
            captured["welcome_email"] = to_email
            captured["setup_otp"] = setup_otp
            return True

        async def _fake_nudge(to_email, name, message, trainer_name):
            captured["nudge_email"] = to_email
            captured["nudge_msg"] = message
            return True

        with patch("routes.instructor.send_pilot_welcome_email", side_effect=_fake_welcome):
            imp = self.client.post(
                "/api/instructor/roster/import",
                headers=t_hdr,
                json={"cohort_id": "onb-cohort", "csv_text": "Meera Rao,meera.onb@hkbk.edu.in"},
            )
        self.assertEqual(imp.status_code, 200, imp.text)
        imp_data = imp.json()
        self.assertEqual(imp_data["imported_count"], 1)
        self.assertEqual(imp_data["emails_sent"], 1)
        self.assertEqual(captured.get("welcome_email"), "meera.onb@hkbk.edu.in")
        learner_id = imp_data["imported"][0]["learner_id"]

        # Learner redeems setup OTP via verify-reset-otp + reset-password
        v_otp = self.client.post(
            "/api/auth/verify-reset-otp",
            json={"email": "meera.onb@hkbk.edu.in", "otp": captured["setup_otp"]},
        )
        self.assertEqual(v_otp.status_code, 200, v_otp.text)

        r_pw = self.client.post(
            "/api/auth/reset-password",
            json={
                "email": "meera.onb@hkbk.edu.in",
                "otp": captured["setup_otp"],
                "new_password": "NewPilotPass!2026",
            },
        )
        self.assertEqual(r_pw.status_code, 200, r_pw.text)

        # Learner logs in -> needs_consent must be True, must_reset_password False
        login = self.client.post(
            "/api/auth/login",
            json={"email": "meera.onb@hkbk.edu.in", "password": "NewPilotPass!2026"},
        )
        self.assertEqual(login.status_code, 200, login.text)
        login_data = login.json()
        self.assertTrue(login_data["user"]["needs_consent"])
        self.assertFalse(login_data["user"]["must_reset_password"])
        l_hdr = {"Authorization": f"Bearer {login_data['token']}"}

        # Rejects false consent with 400
        bad_c = self.client.post(
            "/api/auth/confirm-consent",
            headers=l_hdr,
            json={"age_confirmed_18_plus": False, "pilot_consent": True},
        )
        self.assertEqual(bad_c.status_code, 400)

        # Accepts valid consent -> needs_consent becomes False
        ok_c = self.client.post(
            "/api/auth/confirm-consent",
            headers=l_hdr,
            json={"age_confirmed_18_plus": True, "pilot_consent": True, "consent_version": "pilot_v1"},
        )
        self.assertEqual(ok_c.status_code, 200, ok_c.text)
        self.assertFalse(ok_c.json()["user"]["needs_consent"])

        prof = self.client.get("/api/auth/profile", headers=l_hdr)
        self.assertEqual(prof.status_code, 200)
        self.assertFalse(prof.json()["user"]["needs_consent"])

        # Instructor sends Quiet Nudge with send_email=True
        with patch("routes.instructor.send_pilot_nudge_email", side_effect=_fake_nudge):
            nudge = self.client.post(
                f"/api/instructor/interventions/{learner_id}/nudge",
                headers=t_hdr,
                json={"cohort_id": "onb-cohort", "message": "Complete PL1_A before Friday.", "send_email": True},
            )
        self.assertEqual(nudge.status_code, 200, nudge.text)
        self.assertTrue(nudge.json()["email_sent"])
        self.assertEqual(captured.get("nudge_email"), "meera.onb@hkbk.edu.in")


if __name__ == "__main__":
    unittest.main()
