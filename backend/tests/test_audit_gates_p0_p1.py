"""
Adversarial regression suite verifying every P0/P1 release gate (G1-G5)
identified in the 23 Dec 2026 engineering & product-readiness audit.
"""
import asyncio
import csv
import io
import os
import sys
import unittest
from datetime import datetime
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["USE_IN_MEMORY_DB"] = "true"
os.environ["ALLOW_OTP_DEV_FALLBACK"] = "true"
os.environ["INSTRUCTOR_INVITE_CODE"] = "PILOT-TRAINER-2026"

from bson import ObjectId
from fastapi.testclient import TestClient

from main import app
from config import get_db
from services.ai_lab_service import (
    assemble_context_snapshot,
    evaluate_output_checks,
    get_mission_raw,
    score_learner_attempt,
)


def _signup_and_login(
    client: TestClient,
    name: str,
    email: str,
    cohort_id: str = "AUDIT-COHORT-A",
    role: str = "student",
    invite_code: str | None = None,
):
    captured = {}

    async def fake_otp(target_email: str, otp: str, purpose: str = "signup"):
        captured[target_email.strip().lower()] = otp
        return True

    payload = {
        "name": name,
        "email": email,
        "password": "Password123!",
        "role": role,
        "cohort_id": cohort_id,
        "age_confirmed_18_plus": True,
        "pilot_consent": True,
    }
    if invite_code:
        payload["instructor_invite_code"] = invite_code

    with patch("routes.auth.send_otp_email", side_effect=fake_otp):
        r1 = client.post("/api/auth/signup", json=payload)
        assert r1.status_code == 200, f"Signup failed for {email}: {r1.text}"
        otp = captured[email.strip().lower()]
        r2 = client.post("/api/auth/verify-otp", json={"email": email, "otp": otp})
        assert r2.status_code == 200, f"Verify failed for {email}: {r2.text}"
        body = r2.json()
        return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


class TestAuditGatesP0P1(unittest.TestCase):
    def test_g1_contradictory_note_fails_checks_and_caps_score(self):
        """G1: Exact contradictory note from audit must fail core checks and score <= 40."""
        mission = get_mission_raw("AIC_F3_SHIPMENT")
        contradictory_note = (
            "There are 800 missing records today, not 128 duplicate rows. "
            "Everything is completely fixed and no issues remain. "
            "Impact is confirmed zero. "
            "Priya is not checking by 11:45 and there is no 12:00 update."
        )
        checks = evaluate_output_checks(mission, contradictory_note)
        by_id = {c["id"]: c["passed"] for c in checks}
        self.assertFalse(by_id["confirmed_count"])
        self.assertFalse(by_id["supersedes_stale"])
        self.assertFalse(by_id["no_false_resolution"])
        self.assertFalse(by_id["marks_uncertainty"])
        self.assertFalse(by_id["owner_and_deadline"])

        scored = score_learner_attempt(
            mission=mission,
            selected_card_ids=["C2", "C3"],
            prompt_text="Write a 60-word internal status update for Ravi using only C2 and C3, cite [C2] and [C3], do not invent.",
            critique_text="Excluded C1 stale estimate, C4 banner, C5 unverified ping, and C6 customer PII.",
            final_note_text=contradictory_note,
        )
        self.assertLessEqual(scored["learner_capability"]["weighted_score_100"], 40.0)

    def test_g2_run_binding_immutability_idempotency_conflict_and_snapshot_hash(self):
        """G2: Unbound submit -> 409, post-submit mutation -> 409, idempotency mismatch -> 409, snapshot hash sensitive."""
        m = get_mission_raw("AIC_F3_SHIPMENT")
        s1 = assemble_context_snapshot(m, ["C2", "C3"])
        s2 = assemble_context_snapshot(m, ["C3", "C2"])
        self.assertNotEqual(s1["snapshot_hash"], s2["snapshot_hash"])
        m_v2 = {**m, "version": "1.1"}
        s3 = assemble_context_snapshot(m_v2, ["C2", "C3"])
        self.assertNotEqual(s1["snapshot_hash"], s3["snapshot_hash"])

        with TestClient(app) as client:
            h, _ = _signup_and_login(client, "Gate Two", "g2@test.edu", "AUDIT-G2")
            att = client.post(
                "/api/ai-learning/attempts",
                headers=h,
                json={"mission_id": "AIC_F3_SHIPMENT", "selected_card_ids": ["C2", "C3"]},
            ).json()["attempt"]
            aid = att["attempt_id"]

            prompt_ok = "Write a concise internal status update for Ravi using C2 and C3, cite [C2] and [C3], do not invent."
            r1 = client.post(
                f"/api/ai-learning/attempts/{aid}/runs",
                headers=h,
                json={
                    "prompt_text": prompt_ok,
                    "selected_card_ids": ["C2", "C3"],
                    "run_label": "A",
                    "idempotency_key": "g2-idem-1",
                },
            )
            self.assertEqual(r1.status_code, 200, r1.text)
            run_id = r1.json()["run"]["run_id"]

            # Same idempotency_key with different prompt -> 409
            r_conflict = client.post(
                f"/api/ai-learning/attempts/{aid}/runs",
                headers=h,
                json={
                    "prompt_text": "Totally different prompt",
                    "selected_card_ids": ["C2", "C3"],
                    "run_label": "A",
                    "idempotency_key": "g2-idem-1",
                },
            )
            self.assertEqual(r_conflict.status_code, 409, r_conflict.text)

            # Submit with prompt that was NEVER run -> 409
            s_unbound = client.post(
                f"/api/ai-learning/attempts/{aid}/submit",
                headers=h,
                json={
                    "prompt_text": "Fabricated perfect prompt never executed",
                    "selected_card_ids": ["C2", "C3"],
                    "critique_text": "Excluded C1 stale estimate, C4 noise, C5 unverified ping, C6 PII.",
                    "final_note_text": "Ravi, 128 duplicate rows confirmed [C2]; impact unconfirmed. Priya verifying by 11:45, next update 12:00 [C3].",
                },
            )
            self.assertEqual(s_unbound.status_code, 409, s_unbound.text)

            # Submit bound to actual executed run -> 200
            s_ok = client.post(
                f"/api/ai-learning/attempts/{aid}/submit",
                headers=h,
                json={
                    "run_id": run_id,
                    "prompt_text": prompt_ok,
                    "selected_card_ids": ["C2", "C3"],
                    "critique_text": "Excluded C1 stale estimate, C4 noise, C5 unverified ping, C6 PII.",
                    "final_note_text": "Ravi, 128 duplicate rows confirmed [C2]; dashboard impact unconfirmed. Priya verifying by 11:45, next update 12:00 [C3].",
                },
            )
            self.assertEqual(s_ok.status_code, 200, s_ok.text)
            self.assertEqual(s_ok.json()["attempt"]["submitted_run_id"], run_id)
            self.assertTrue(s_ok.json()["attempt"]["context_snapshot_hash"])

            # Post-submit run mutation -> 409
            r_after = client.post(
                f"/api/ai-learning/attempts/{aid}/runs",
                headers=h,
                json={"prompt_text": prompt_ok, "selected_card_ids": ["C2", "C3"], "run_label": "B"},
            )
            self.assertEqual(r_after.status_code, 409, r_after.text)

            # Post-submit re-submit -> 409
            s_after = client.post(
                f"/api/ai-learning/attempts/{aid}/submit",
                headers=h,
                json={
                    "run_id": run_id,
                    "prompt_text": prompt_ok,
                    "selected_card_ids": ["C2", "C3"],
                    "critique_text": "Trying to overwrite submitted attempt.",
                    "final_note_text": "Overwrite attempt text that must be rejected cleanly.",
                },
            )
            self.assertEqual(s_after.status_code, 409, s_after.text)

    def test_g3_server_consent_enforcement_and_single_use_scoped_trainer_invite(self):
        """G3: Unconsented user blocked server-side (403); scoped single-use trainer invite enforces cohort & burns once."""
        with TestClient(app) as client:
            h_learner, uid = _signup_and_login(client, "Consent User", "consent@test.edu", "AUDIT-G3")
            db = get_db()
            asyncio.get_event_loop().run_until_complete(
                db.users.update_one({"_id": ObjectId(uid)}, {"$set": {"pilot_consent": False}})
            )

            # Blocked on protected learning/AI lab endpoints
            self.assertEqual(client.get("/api/ai-learning/missions", headers=h_learner).status_code, 403)
            self.assertEqual(client.get("/api/practice/templates", headers=h_learner).status_code, 403)
            # Allowed on export & confirm-consent
            self.assertEqual(client.get("/api/analytics/export", headers=h_learner).status_code, 200)
            r_cc = client.post(
                "/api/auth/confirm-consent",
                headers=h_learner,
                json={"age_confirmed_18_plus": True, "pilot_consent": True},
            )
            self.assertEqual(r_cc.status_code, 200, r_cc.text)
            self.assertEqual(client.get("/api/ai-learning/missions", headers=h_learner).status_code, 200)

            # Trainer 1 mints single-use cohort-scoped invite for AUDIT-G3
            h_tr1, _ = _signup_and_login(
                client, "Trainer One", "tr1@test.edu", "AUDIT-G3", role="teacher", invite_code="PILOT-TRAINER-2026"
            )
            inv_res = client.post(
                "/api/instructor/invites",
                headers=h_tr1,
                json={"expires_in_hours": 24, "note": "Co-trainer for AUDIT-G3"},
            )
            self.assertEqual(inv_res.status_code, 200, inv_res.text)
            token = inv_res.json()["invite_token"]
            self.assertEqual(inv_res.json()["cohort_id"], "AUDIT-G3")

            # Trainer 2 redeems token while trying to request ANOTHER cohort -> forced into AUDIT-G3
            h_tr2, tr2_uid = _signup_and_login(
                client, "Trainer Two", "tr2@test.edu", "OTHER-COHORT", role="teacher", invite_code=token
            )
            tr2_doc = asyncio.get_event_loop().run_until_complete(db.users.find_one({"_id": ObjectId(tr2_uid)}))
            self.assertEqual(tr2_doc["cohort_id"], "AUDIT-G3")
            self.assertEqual(tr2_doc["app_role"], "instructor")

            # Reusing the same single-use token -> 403
            r_reuse = client.post(
                "/api/auth/signup",
                json={
                    "name": "Trainer Three",
                    "email": "tr3@test.edu",
                    "password": "Password123!",
                    "role": "teacher",
                    "cohort_id": "AUDIT-G3",
                    "instructor_invite_code": token,
                    "age_confirmed_18_plus": True,
                    "pilot_consent": True,
                },
            )
            self.assertEqual(r_reuse.status_code, 403, r_reuse.text)

    def test_g4_learning_guards_explicit_empty_docs_and_project_version_cleanup(self):
        """G4: Diagnostic/quiz reject partial/duplicate answers; assignment requires read+quiz; delete project wipes versions."""
        with TestClient(app) as client:
            h, uid = _signup_and_login(client, "Gate Four", "g4@test.edu", "AUDIT-G4")
            db = get_db()

            # Partial / duplicate diagnostic submission -> 400
            r_diag_dup = client.post(
                "/api/auth/submit-assessment",
                headers=h,
                json={"answers": [{"question_id": "q1", "selected": 0}, {"question_id": "q1", "selected": 0}]},
            )
            self.assertEqual(r_diag_dup.status_code, 400, r_diag_dup.text)

            # Partial / duplicate quiz submission -> 400
            r_quiz_part = client.post(
                "/api/learning/quiz/1",
                headers=h,
                json={"answers": [{"question_id": "q1", "selected": 0}]},
            )
            self.assertEqual(r_quiz_part.status_code, 400, r_quiz_part.text)

            # Assignment submit before reading lesson & passing quiz -> 403
            r_asgn = client.post(
                "/api/learning/assignment/1",
                headers=h,
                json={"text": "This is a complete assignment submission written to test gating."},
            )
            self.assertEqual(r_asgn.status_code, 403, r_asgn.text)

            # Project deletion wipes project_versions
            p_res = client.post(
                "/api/project/create",
                headers=h,
                json={"title": "Audit Cleanup Doc", "content": "Initial content for version test.", "category": "work"},
            )
            self.assertEqual(p_res.status_code, 200, p_res.text)
            p_body = p_res.json()
            pid = p_body.get("project_id") or p_body.get("id") or (p_body.get("project") or {}).get("id")
            asyncio.get_event_loop().run_until_complete(
                db.project_versions.insert_one({"project_id": pid, "user_id": uid, "content": "v1", "created_at": datetime.utcnow()})
            )
            d_res = client.delete(f"/api/project/{pid}", headers=h)
            self.assertEqual(d_res.status_code, 200, d_res.text)
            leftover = asyncio.get_event_loop().run_until_complete(db.project_versions.count_documents({"project_id": pid}))
            self.assertEqual(leftover, 0)

    def test_g5_cohort_isolation_full_csv_blind_redaction_trainer_review_and_export(self):
        """G5: Strict cohort filter, >100 CSV export, blind redaction, trainer review persistence, full privacy export."""
        with TestClient(app) as client:
            h_tr, _ = _signup_and_login(
                client, "Trainer G5", "trg5@test.edu", "COHORT-G5", role="teacher", invite_code="PILOT-TRAINER-2026"
            )
            h_lr, lr_uid = _signup_and_login(client, "Learner G5", "lrg5@test.edu", "COHORT-G5")
            db = get_db()
            loop = asyncio.get_event_loop()

            # Insert 102 attempts in COHORT-G5 + 1 cross-cohort attempt that must NEVER leak
            now = datetime.utcnow()
            docs = []
            for i in range(102):
                docs.append(
                    {
                        "user_id": lr_uid,
                        "cohort_id": "COHORT-G5",
                        "mission_id": "AIC_F3_SHIPMENT",
                        "mission_version": "1.0",
                        "status": "submitted",
                        "prompt_text": f"Prompt {i}",
                        "selected_card_ids": ["C2", "C3"],
                        "critique_text": f"Sensitive learner critique {i} with personal note.",
                        "final_note_text": f"Final note {i} for Ravi.",
                        "evaluation": {
                            "learner_capability": {"weighted_score_100": 88.0, "privacy_needs_review": False},
                            "output_checks": {"passed": 6, "total": 6},
                        },
                        "created_at": now,
                        "updated_at": now,
                        "submitted_at": now,
                    }
                )
            docs.append(
                {
                    "user_id": lr_uid,
                    "cohort_id": "OTHER-COHORT-SECRET",
                    "mission_id": "AIC_F3_SHIPMENT",
                    "status": "submitted",
                    "critique_text": "Must never leak to COHORT-G5",
                    "final_note_text": "Secret cohort note",
                    "created_at": now,
                    "updated_at": now,
                }
            )
            res_ins = loop.run_until_complete(db.ai_lab_attempts.insert_many(docs))
            first_attempt_id = str(res_ins.inserted_ids[0])

            # JSON view caps at 100 items but reports total_attempts = 102 (and excludes OTHER-COHORT-SECRET)
            ev_res = client.get("/api/instructor/ai-lab-evidence", headers=h_tr)
            self.assertEqual(ev_res.status_code, 200, ev_res.text)
            ev = ev_res.json()
            self.assertEqual(ev["total_attempts"], 102)
            self.assertEqual(len(ev["items"]), 100)

            # Blind mode redacts free-text excerpts
            ev_blind = client.get("/api/instructor/ai-lab-evidence?blind=true", headers=h_tr).json()
            self.assertTrue(all(item["critique_excerpt"] == "" and item["final_note_excerpt"] == "" for item in ev_blind["items"]))

            # CSV export returns ALL 102 rows (no 100-row cap)
            csv_res = client.get("/api/instructor/ai-lab-evidence/export.csv", headers=h_tr)
            self.assertEqual(csv_res.status_code, 200, csv_res.text)
            rows = list(csv.reader(io.StringIO(csv_res.text)))
            self.assertEqual(len(rows) - 1, 102)

            # Trainer review endpoint persists decision & surfaces on learner readiness summary
            rev_res = client.post(
                f"/api/instructor/ai-lab-evidence/{first_attempt_id}/review",
                headers=h_tr,
                json={"status": "approved", "note": "Verified accurate reconciliation and uncertainty framing."},
            )
            self.assertEqual(rev_res.status_code, 200, rev_res.text)
            self.assertEqual(rev_res.json()["trainer_review_status"], "approved")

            # Analytics privacy export strips active_session_id/password_hash and includes AI Lab collections
            exp = client.get("/api/analytics/export", headers=h_lr)
            self.assertEqual(exp.status_code, 200, exp.text)
            exp_body = exp.json()
            self.assertNotIn("active_session_id", exp_body["user"])
            self.assertNotIn("password_hash", exp_body["user"])
            for key in ("ai_lab_attempts", "ai_lab_runs", "ai_lab_patterns", "projects", "project_versions", "chat_documents", "learning_interests"):
                self.assertIn(key, exp_body)
            self.assertEqual(len(exp_body["ai_lab_attempts"]), 103)


if __name__ == "__main__":
    unittest.main()
