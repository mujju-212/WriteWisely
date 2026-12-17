"""
tests/test_pilot_audit_hardening.py — Comprehensive Verification for Pilot Audit Fixes (P0 & P1)

Covers:
1. Exact paired uplift: wrong pair (PL1_A + PL7_B), different learners, multiple baselines
   (first chronological attempt only), reversed order (transfer before baseline), zero score (0.0),
   unscored exclusion, median gain, and dropout count.
2. Verifiable 5-axis rubric scores + verbatim evidence-in-draft validation (incomplete axes or
   fabricated quotes route to unscored human review; overall score computed deterministically).
3. Trainer-released unseen transfer lock (403 before release, 200 after release) and distinct
   (user_id, task_id) linked revision loop counting.
4. Explicit reporting timezone (Asia/Kolkata) consistency across the 04:08 IST midnight boundary.
5. Rendered PDF text extraction (0.0 preserved, ASCII INR without rupee tofu, Practice Bands)
   and External Minimal CSV (zero IDs, comments, trainer identity, or raw telemetry).
6. Hard LLM provider invocation ceiling independent of accepted scores.
7. Recoverable onboarding (failed welcome email tracked as invite_status='failed' + resend recovery).
"""

import asyncio
import csv
import io
import os
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["USE_IN_MEMORY_DB"] = "true"
os.environ["AUTO_START_LOCAL_MONGO"] = "false"
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ.setdefault("INSTRUCTOR_INVITE_CODE", "AUDIT-INST-2026")
os.environ["REPORTING_TIMEZONE"] = "Asia/Kolkata"

from bson import ObjectId  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pypdf import PdfReader  # noqa: E402

import config  # noqa: E402
from main import app  # noqa: E402
from services.placement_evaluator import evaluate_placement_submission  # noqa: E402
from services.time_utils import reporting_day_bounds_utc, reporting_today_str  # noqa: E402


def _make_auth_header(client: TestClient, name: str, email: str, cohort_id: str, is_instructor: bool = False):
    payload = {
        "name": name,
        "email": email,
        "phone": "9876543210",
        "password": "Password123!",
        "role": "teacher" if is_instructor else "student",
        "age_confirmed_18_plus": True,
        "pilot_consent": True,
        "cohort_id": cohort_id,
    }
    if is_instructor:
        payload["instructor_invite_code"] = (getattr(config, "INSTRUCTOR_INVITE_CODE", "") or "AUDIT-INST-2026")

    captured_otp = {}

    async def _capture_otp(to_email, otp, purpose="signup"):
        captured_otp["otp"] = otp
        return True

    with patch("routes.auth.send_otp_email", side_effect=_capture_otp):
        r1 = client.post("/api/auth/signup", json=payload)
        assert r1.status_code == 200, r1.text

    r2 = client.post("/api/auth/verify-otp", json={"email": email, "otp": captured_otp["otp"]})
    assert r2.status_code == 200, r2.text
    data = r2.json()
    return {"Authorization": f"Bearer {data['token']}"}, data["user"]


class TestPilotAuditHardening(unittest.TestCase):
    def test_1_exact_paired_uplift_all_edge_cases(self):
        """Wrong pair, different learners, repeat baselines, reversed order, zero score, unscored."""
        with TestClient(app) as client:
            cohort = "AUDIT-PAIR-01"
            inst_h, _ = _make_auth_header(client, "Prof. Audit", "inst_pair@audit.edu", cohort, is_instructor=True)
            _, u_wrong = _make_auth_header(client, "Wrong Pair", "u_wrong@audit.edu", cohort)
            _, u_diff_a = _make_auth_header(client, "Diff A", "u_diff_a@audit.edu", cohort)
            _, u_diff_b = _make_auth_header(client, "Diff B", "u_diff_b@audit.edu", cohort)
            _, u_repeat = _make_auth_header(client, "Repeat Base", "u_repeat@audit.edu", cohort)
            _, u_rev = _make_auth_header(client, "Reversed", "u_rev@audit.edu", cohort)
            _, u_zero = _make_auth_header(client, "Zero Base", "u_zero@audit.edu", cohort)
            _, u_unscored = _make_auth_header(client, "Unscored", "u_unscored@audit.edu", cohort)

            t0 = datetime(2026, 12, 10, 10, 0, 0)
            db = config.get_db()

            def rec(uid, tid, score, dt, status="scored", parent=None):
                return {
                    "_id": ObjectId(),
                    "user_id": uid,
                    "cohort_id": cohort,
                    "task_id": tid,
                    "task_mode": "unaided",
                    "attempt_stage": "revision" if parent else "draft",
                    "parent_submission_id": str(parent) if parent else None,
                    "review_status": status,
                    "overall_score": score,
                    "submitted_at": dt,
                    "word_count": 95,
                }

            docs = [
                # 1. Wrong pair: PL1_A (4.0) + PL7_B (9.0) -> MUST NOT PAIR!
                rec(u_wrong["id"], "PL1_A", 4.0, t0),
                rec(u_wrong["id"], "PL7_B", 9.0, t0 + timedelta(days=2)),
                # 2. Different learners: u_diff_a does PL1_A, u_diff_b does PL1_B -> MUST NOT PAIR!
                rec(u_diff_a["id"], "PL1_A", 5.0, t0),
                rec(u_diff_b["id"], "PL1_B", 8.0, t0 + timedelta(days=2)),
                # 3. Multiple baselines: 4.0 then 8.0, then PL1_B 9.0 -> MUST use FIRST baseline (4.0), delta = +5.0!
                rec(u_repeat["id"], "PL1_A", 4.0, t0),
                rec(u_repeat["id"], "PL1_A", 8.0, t0 + timedelta(hours=3)),
                rec(u_repeat["id"], "PL1_B", 9.0, t0 + timedelta(days=2)),
                # 4. Reversed order: PL1_B BEFORE PL1_A -> MUST BE EXCLUDED!
                rec(u_rev["id"], "PL1_B", 8.0, t0),
                rec(u_rev["id"], "PL1_A", 5.0, t0 + timedelta(days=1)),
                # 5. Zero baseline: PL7_A (0.0) -> PL7_B (6.0) -> MUST PRESERVE 0.0, delta = +6.0!
                rec(u_zero["id"], "PL7_A", 0.0, t0),
                rec(u_zero["id"], "PL7_B", 6.0, t0 + timedelta(days=3)),
                # 6. Unscored transfer: PL1_A (5.0) + PL1_B (unscored) -> MUST NOT PAIR!
                rec(u_unscored["id"], "PL1_A", 5.0, t0),
                rec(u_unscored["id"], "PL1_B", None, t0 + timedelta(days=2), status="unscored"),
            ]
            asyncio.run(db.practice_records.insert_many(docs))

            res = client.get(f"/api/instructor/cohort-summary?cohort_id={cohort}", headers=inst_h)
            self.assertEqual(res.status_code, 200, res.text)
            s = res.json()

            # Only u_repeat (4.0 -> 9.0, +5.0) and u_zero (0.0 -> 6.0, +6.0) are valid matched pairs!
            self.assertEqual(s["paired_learners_count"], 2)
            self.assertEqual(s["paired_baseline_avg"], 2.0)   # (4.0 + 0.0) / 2
            self.assertEqual(s["paired_transfer_avg"], 7.5)   # (9.0 + 6.0) / 2
            self.assertEqual(s["paired_uplift_delta"], 5.5)   # (+5.0 + +6.0) / 2
            self.assertEqual(s["paired_uplift_median"], 5.5)
            self.assertGreaterEqual(s["baseline_only_dropout_count"], 3)
            self.assertGreaterEqual(s["reversed_order_excluded"], 1)

    def test_2_five_axis_rubric_and_evidence_quote_verification(self):
        """Reject <5 rubric axes and fabricated quotes not in draft; compute overall deterministically."""
        task = {"task_id": "PL1_A", "title": "Status Update", "prompt": "Write update", "min_words": 20, "max_words": 150}
        draft = "Hi Karthik, shipment records from Chennai port are missing. Rohan will verify by 2:30 PM today."

        # Case A: Only 3 rubric axes returned -> MUST be unscored
        partial_llm = {
            "ok": True,
            "data": {
                "overall_score": 8.5,
                "rubric_scores": {"purpose": 8.0, "clarity": 8.5, "tone": 9.0},
                "criterion_feedback": {
                    "purpose": {"feedback": "Clear", "evidence_quote": "shipment records from Chennai port", "revision_question": "Q?"}
                },
            },
            "provider": "gemini",
            "model_name": "gemini-test",
        }
        with patch("services.placement_evaluator.evaluate_rubric_llm", new=AsyncMock(return_value=partial_llm)):
            res_partial = asyncio.run(evaluate_placement_submission(task, draft))
        self.assertEqual(res_partial["review_status"], "unscored")
        self.assertIsNone(res_partial["overall_score"])
        self.assertEqual(res_partial["evaluation_error"], "incomplete_rubric_scores")

        # Case B: All 5 axes returned, but fabricated quote NOT in draft -> MUST be unscored
        fake_quote_llm = {
            "ok": True,
            "data": {
                "overall_score": 8.0,
                "rubric_scores": {"purpose": 8, "accuracy": 8, "clarity": 8, "tone": 8, "next_action": 8},
                "criterion_feedback": {
                    "purpose": {"feedback": "Good", "evidence_quote": "This sentence was never written by the student", "revision_question": "Q?"},
                },
            },
            "provider": "gemini",
            "model_name": "gemini-test",
        }
        with patch("services.placement_evaluator.evaluate_rubric_llm", new=AsyncMock(return_value=fake_quote_llm)):
            res_fake = asyncio.run(evaluate_placement_submission(task, draft))
        self.assertEqual(res_fake["review_status"], "unscored")
        self.assertIsNone(res_fake["overall_score"])
        self.assertEqual(res_fake["evaluation_error"], "unverified_evidence_quote")

        # Case C: All 5 axes + verbatim quote in draft -> scored with deterministic average (not arbitrary LLM overall)
        valid_llm = {
            "ok": True,
            "data": {
                "overall_score": 9.9,  # Contradicts axes (avg = 7.0) -> must be ignored!
                "rubric_scores": {"purpose": 6, "accuracy": 7, "clarity": 7, "tone": 8, "next_action": 7},
                "criterion_feedback": {
                    "purpose": {"feedback": "Clear", "evidence_quote": "shipment records from Chennai port are missing", "revision_question": "Add ETA?"},
                },
            },
            "provider": "gemini",
            "model_name": "gemini-test",
        }
        with patch("services.placement_evaluator.evaluate_rubric_llm", new=AsyncMock(return_value=valid_llm)):
            res_valid = asyncio.run(evaluate_placement_submission(task, draft))
        self.assertEqual(res_valid["review_status"], "scored")
        self.assertEqual(res_valid["overall_score"], 7.0)

    def test_3_transfer_release_lock_and_distinct_revision_loops(self):
        """Unseen transfer briefs locked until trainer releases; 2-loop counts distinct tasks."""
        with TestClient(app) as client:
            cohort = "AUDIT-REL-01"
            inst_h, _ = _make_auth_header(client, "Prof. Rel", "inst_rel@audit.edu", cohort, is_instructor=True)
            st_h, st_u = _make_auth_header(client, "Learner Rel", "st_rel@audit.edu", cohort)

            # Before release: PL1_B is locked in catalog & 403 on submit
            tpls = client.get("/api/practice/templates?track=placement_lab", headers=st_h).json()["templates"]
            pl1_b = next(t for t in tpls if t["task_id"] == "PL1_B")
            self.assertTrue(pl1_b["locked"])
            self.assertEqual(pl1_b["prompt"], "")

            r_lock = client.post(
                "/api/practice/submit",
                headers=st_h,
                json={"task_id": "PL1_B", "text": "Trying to submit unreleased transfer brief.", "mode": "unaided"},
            )
            self.assertEqual(r_lock.status_code, 403)

            # Instructor releases PL1_B
            r_rel = client.post(
                "/api/instructor/transfer-release",
                headers=inst_h,
                json={"task_ids": ["PL1_B"], "release_all": False},
            )
            self.assertEqual(r_rel.status_code, 200)

            # Now PL1_B is unlocked and accepts submission
            r_ok = client.post(
                "/api/practice/submit",
                headers=st_h,
                json={"task_id": "PL1_B", "text": "Duplicate carrier feed reported; Rohan checking by 5 PM.", "mode": "unaided"},
            )
            self.assertEqual(r_ok.status_code, 200, r_ok.text)

            # Distinct revision loop check: 2 revisions on the SAME task (PL2) = 1 loop (NOT 2-loop completer!)
            db = config.get_db()
            d1_id = ObjectId()
            asyncio.run(db.practice_records.insert_many([
                {"_id": d1_id, "user_id": st_u["id"], "cohort_id": cohort, "task_id": "PL2", "attempt_stage": "draft", "review_status": "unscored", "submitted_at": datetime.utcnow()},
                {"_id": ObjectId(), "user_id": st_u["id"], "cohort_id": cohort, "task_id": "PL2", "attempt_stage": "revision", "parent_submission_id": str(d1_id), "review_status": "unscored", "submitted_at": datetime.utcnow()},
                {"_id": ObjectId(), "user_id": st_u["id"], "cohort_id": cohort, "task_id": "PL2", "attempt_stage": "revision", "parent_submission_id": str(d1_id), "review_status": "unscored", "submitted_at": datetime.utcnow()},
            ]))
            s1 = client.get(f"/api/instructor/cohort-summary?cohort_id={cohort}", headers=inst_h).json()
            self.assertEqual(s1["one_loop_completers"], 1)
            self.assertEqual(s1["revision_loop_completers"], 0)  # Must NOT double-count retries on same task!

            # Add 1 linked revision on a SECOND distinct task (PL3) -> now 2-loop completer == 1!
            d2_id = ObjectId()
            asyncio.run(db.practice_records.insert_many([
                {"_id": d2_id, "user_id": st_u["id"], "cohort_id": cohort, "task_id": "PL3", "attempt_stage": "draft", "review_status": "unscored", "submitted_at": datetime.utcnow()},
                {"_id": ObjectId(), "user_id": st_u["id"], "cohort_id": cohort, "task_id": "PL3", "attempt_stage": "revision", "parent_submission_id": str(d2_id), "review_status": "unscored", "submitted_at": datetime.utcnow()},
            ]))
            s2 = client.get(f"/api/instructor/cohort-summary?cohort_id={cohort}", headers=inst_h).json()
            self.assertEqual(s2["revision_loop_completers"], 1)

    def test_4_india_midnight_boundary_timezone_consistency(self):
        """At 04:08 IST (22:38 UTC previous day), reporting_today_str and day bounds agree on IST date."""
        utc_dt = datetime(2026, 12, 19, 22, 38, 0)  # 2026-12-20 04:08:00 IST
        day_str = reporting_today_str(utc_dt)
        self.assertEqual(day_str, "2026-12-20")
        start_utc, end_utc = reporting_day_bounds_utc(day_str)
        self.assertEqual(start_utc, datetime(2026, 12, 19, 18, 30, 0))
        self.assertEqual(end_utc, datetime(2026, 12, 20, 18, 30, 0))
        self.assertTrue(start_utc <= utc_dt < end_utc)

    def test_5_rendered_pdf_text_zero_score_inr_and_external_minimal_csv(self):
        """PDF renders 0.0 (not dash), ASCII INR (no rupee tofu), Practice Bands; minimal CSV strips PII/IDs/notes/telemetry."""
        with TestClient(app) as client:
            cohort = "AUDIT-EXP-01"
            inst_h, _ = _make_auth_header(client, "Prof. Exp", "inst_exp@audit.edu", cohort, is_instructor=True)
            _, st_u = _make_auth_header(client, "Asha Student", "asha_exp@audit.edu", cohort)

            db = config.get_db()
            t0 = datetime(2026, 12, 10, 10, 0, 0)
            asyncio.run(db.practice_records.insert_many([
                {
                    "_id": ObjectId(),
                    "user_id": st_u["id"],
                    "cohort_id": cohort,
                    "task_id": "PL1_A",
                    "task_mode": "unaided",
                    "attempt_stage": "draft",
                    "review_status": "instructor_verified",
                    "overall_score": 0.0,
                    "rubric_scores": {"purpose": 0, "accuracy": 0, "clarity": 0, "tone": 0, "next_action": 0},
                    "override_reason": "Sensitive internal trainer note",
                    "instructor_override": {"comment": "Private comment", "overridden_by": "inst_exp@audit.edu"},
                    "originality_telemetry": {"typed_ratio_pct": 88.0, "paste_count": 1},
                    "submitted_at": t0,
                    "word_count": 50,
                },
                {
                    "_id": ObjectId(),
                    "user_id": st_u["id"],
                    "cohort_id": cohort,
                    "task_id": "PL1_B",
                    "task_mode": "unaided",
                    "attempt_stage": "draft",
                    "review_status": "scored",
                    "overall_score": 8.0,
                    "rubric_scores": {"purpose": 8, "accuracy": 8, "clarity": 8, "tone": 8, "next_action": 8},
                    "submitted_at": t0 + timedelta(days=2),
                    "word_count": 95,
                },
            ]))

            # 1. Verify actual extracted PDF text
            pdf_res = client.get(f"/api/instructor/export.pdf?cohort_id={cohort}", headers=inst_h)
            self.assertEqual(pdf_res.status_code, 200)
            reader = PdfReader(io.BytesIO(pdf_res.content))
            extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
            self.assertIn("0.0 -> 8.0", extracted)
            self.assertIn("INR ", extracted)
            self.assertNotIn("₹", extracted)
            self.assertNotIn("Job-Ready", extracted)
            self.assertIn("Strong (Practice Band)", extracted)

            # 2. Verify External Minimal CSV strips IDs, trainer identity, comments, and raw telemetry
            csv_res = client.get(f"/api/instructor/export.csv?cohort_id={cohort}&minimal=true", headers=inst_h)
            self.assertEqual(csv_res.status_code, 200)
            rows = list(csv.reader(io.StringIO(csv_res.text)))
            header = rows[0]
            body = csv_res.text
            for forbidden_col in ("submission_id", "learner_name", "learner_email", "overridden_by", "instructor_comment", "orig_paste_count"):
                self.assertNotIn(forbidden_col, header)
            self.assertNotIn("asha_exp@audit.edu", body)
            self.assertNotIn("inst_exp@audit.edu", body)
            self.assertNotIn("Private comment", body)
            self.assertNotIn("Sensitive internal trainer note", body)

    def test_6_provider_invocation_cap_enforced_even_on_unscored_failures(self):
        """Provider invocation ceiling blocks calls even when prior evaluations returned unscored."""
        with TestClient(app) as client:
            cohort = "AUDIT-CAP-01"
            st_h, _ = _make_auth_header(client, "Cap Learner", "cap@audit.edu", cohort)
            with patch("routes.practice.PILOT_MAX_PROVIDER_CALLS_PER_LEARNER", 2):
                r1 = client.post("/api/practice/submit", headers=st_h, json={"task_id": "PL1_A", "text": "First draft text here.", "mode": "unaided"})
                r2 = client.post("/api/practice/submit", headers=st_h, json={"task_id": "PL1_A", "text": "Second draft text here.", "mode": "unaided"})
                self.assertEqual(r1.status_code, 200)
                self.assertEqual(r2.status_code, 200)
                self.assertEqual(r1.json()["review_status"], "unscored")
                # 3rd call MUST be blocked with 429 even though 0 scored reviews exist!
                r3 = client.post("/api/practice/submit", headers=st_h, json={"task_id": "PL1_A", "text": "Third draft text here.", "mode": "unaided"})
                self.assertEqual(r3.status_code, 429)

    def test_7_recoverable_onboarding_invite_status_and_resend(self):
        """Failed welcome email sets invite_status='failed' and resend-invite recovers to 'sent'."""
        with TestClient(app) as client:
            cohort = "AUDIT-INV-01"
            inst_h, _ = _make_auth_header(client, "Prof. Inv", "inst_inv@audit.edu", cohort, is_instructor=True)

            with patch("routes.instructor.send_pilot_welcome_email", new=AsyncMock(return_value=False)):
                imp = client.post(
                    "/api/instructor/roster/import",
                    headers=inst_h,
                    json={"csv_text": "name,email\nPriya Nair,priya_inv@audit.edu"},
                )
            self.assertEqual(imp.status_code, 200, imp.text)
            imp_data = imp.json()
            self.assertEqual(imp_data["imported_count"], 1)
            self.assertEqual(imp_data["emails_sent"], 0)
            self.assertEqual(imp_data["emails_failed"], 1)
            self.assertEqual(imp_data["imported"][0]["invite_status"], "failed")
            learner_id = imp_data["imported"][0]["learner_id"]

            # Interventions list surfaces the failed invite
            inter = client.get(f"/api/instructor/interventions?cohort_id={cohort}", headers=inst_h).json()["interventions"]
            row = next(r for r in inter if r["learner_id"] == learner_id)
            self.assertEqual(row["invite_status"], "failed")
            self.assertTrue(any("resend setup code" in f.lower() for f in row["flags"]))

            # Resend succeeds and flips invite_status to 'sent'
            with patch("routes.instructor.send_pilot_welcome_email", new=AsyncMock(return_value=True)):
                resend = client.post(f"/api/instructor/learners/{learner_id}/resend-invite?cohort_id={cohort}", headers=inst_h)
            self.assertEqual(resend.status_code, 200, resend.text)
            self.assertEqual(resend.json()["invite_status"], "sent")
            self.assertTrue(resend.json()["email_sent"])




    def test_sva_no_self_replacement_on_i_was(self):
        from services.local_grammar_engine import LocalGrammarEngine
        engine = LocalGrammarEngine()
        res = engine.analyze_text("I was glad to receive his help.")
        errs = res.get("errors", [])
        self.assertFalse(
            any(str(e.get("word", "")).strip().lower() == "was" and str(e.get("correction", "")).strip().lower() == "was" for e in errs),
            f"Unexpected was->was false positive: {errs}",
        )
        # Global dedupe guard drops any no-op replacement while preserving empty-correction hints
        deduped = engine._dedupe_errors([
            {"word": "was", "correction": "was", "type": "grammar", "position": {"start": 2, "end": 5}},
            {"word": "was written", "correction": "", "type": "style", "position": {"start": 10, "end": 21}},
        ])
        self.assertEqual(len(deduped), 1)
        self.assertEqual(deduped[0]["word"], "was written")


    def test_transfer_template_get_locked_until_release(self):
        """GET /api/practice/templates/PL1_B must return 403 for learners before instructor release, 200 for staff, and 200 after release."""
        with TestClient(app) as client:
            cohort = "AUDIT-TGET-01"
            st_h, _ = _make_auth_header(client, "Lock Learner", "tget_st@audit.edu", cohort)
            inst_h, _ = _make_auth_header(client, "Lock Trainer", "tget_inst@audit.edu", cohort, is_instructor=True)

            # Learner blocked before release
            r_locked = client.get("/api/practice/templates/PL1_B", headers=st_h)
            self.assertEqual(r_locked.status_code, 403)
            self.assertNotIn("prompt", r_locked.text.lower())

            # Instructor can preview before release
            r_staff = client.get("/api/practice/templates/PL1_B", headers=inst_h)
            self.assertEqual(r_staff.status_code, 200)
            self.assertTrue(r_staff.json().get("prompt"))

            # Release PL1_B for cohort
            rel = client.post(
                f"/api/instructor/transfer-release?cohort_id={cohort}",
                headers=inst_h,
                json={"task_ids": ["PL1_B"]},
            )
            self.assertEqual(rel.status_code, 200, rel.text)

            # Learner can now read PL1_B
            r_open = client.get("/api/practice/templates/PL1_B", headers=st_h)
            self.assertEqual(r_open.status_code, 200)
            self.assertTrue(r_open.json().get("prompt"))


if __name__ == "__main__":
    unittest.main()
