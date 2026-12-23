"""
Tests for the 5 hardened shared foundations + AI Communication Lab vertical slice (Section 8 & 11).
"""

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["USE_IN_MEMORY_DB"] = "true"
os.environ["AUTO_START_LOCAL_MONGO"] = "false"
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["INSTRUCTOR_INVITE_CODE"] = "PILOT-TRAINER-2026"
os.environ["ALLOW_OTP_DEV_FALLBACK"] = "true"

from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402
from config import get_db  # noqa: E402
from services.budget_service import reserve_provider_budget  # noqa: E402


def _make_user(client: TestClient, name: str, email: str, cohort: str = "AIC-TEST-01", is_instructor: bool = False):
    payload = {
        "name": name,
        "email": email,
        "password": "Password123!",
        "phone": "9876543210",
        "role": "teacher" if is_instructor else "student",
        "cohort_id": cohort,
        "age_confirmed_18_plus": True,
        "pilot_consent": True,
    }
    if is_instructor:
        payload["instructor_invite_code"] = "PILOT-TRAINER-2026"
    with patch("routes.auth.generate_otp", return_value="654321"):
        r = client.post("/api/auth/signup", json=payload)
    assert r.status_code == 200, r.text
    vr = client.post("/api/auth/verify-otp", json={"email": email, "otp": "654321"})
    assert vr.status_code == 200, vr.text
    lr = client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
    assert lr.status_code == 200, lr.text
    data = lr.json()
    return {"Authorization": f"Bearer {data['token']}"}, data["user"]


class TestFoundationsAndAiLab(unittest.TestCase):
    def test_1_locked_transfer_catalog_dto_zero_leakage(self):
        """GET /api/practice/templates?track=placement_lab must NOT leak scenario, instructions, required_facts, or key_elements on locked transfers."""
        with TestClient(app) as client:
            h, _ = _make_user(client, "Catalog Learner", "cat_leak@test.edu", "CAT-LEAK-01")
            res = client.get("/api/practice/templates?track=placement_lab", headers=h)
            self.assertEqual(res.status_code, 200)
            templates = {t["task_id"]: t for t in res.json()["templates"]}
            for tid in ("PL1_B", "PL7_B"):
                self.assertIn(tid, templates)
                item = templates[tid]
                self.assertTrue(item["locked"])
                self.assertEqual(item["prompt"], "")
                for forbidden in ("scenario", "instructions", "required_facts", "key_elements", "evaluation_criteria", "answer_key"):
                    self.assertNotIn(forbidden, item, f"Locked {tid} leaked field '{forbidden}'")

    def test_2_ai_lab_mission_dto_no_answer_key_and_role_interest_no_rbac_escalation(self):
        """Public AI Lab mission DTO strips answer_key; choosing educator interest never grants instructor RBAC."""
        with TestClient(app) as client:
            h, _ = _make_user(client, "Role Test Learner", "role_esc@test.edu", "ROLE-ESC-01")
            res = client.get("/api/ai-learning/missions", headers=h)
            self.assertEqual(res.status_code, 200)
            missions = res.json()["missions"]
            self.assertEqual(len(missions), 3)
            m = missions[0]
            self.assertEqual(m["mission_id"], "AIC_F3_SHIPMENT")
            self.assertNotIn("answer_key", m)
            self.assertEqual(len(m["source_cards"]), 6)

            # Update learning interest to educator -> must NOT elevate app_role
            upd = client.put(
                "/api/ai-learning/interests",
                headers=h,
                json={"selected_role_track_ids": ["student_placement", "educator"], "goal_note": "Practice teaching prompts"},
            )
            self.assertEqual(upd.status_code, 200)
            self.assertEqual(upd.json()["authoritative_app_role"], "learner")

            # Verify instructor endpoint still returns 403
            inst_try = client.get("/api/instructor/cohort-summary?cohort_id=ROLE-ESC-01", headers=h)
            self.assertEqual(inst_try.status_code, 403)

    def test_3_context_studio_e2e_runs_idempotency_isolation_and_submit(self):
        """Full Section 8 Context Studio flow: Run A (flawed) -> Idempotent retry -> Run B (grounded) -> Submit -> Pattern -> Cross-user isolation."""
        with TestClient(app) as client:
            h1, _ = _make_user(client, "Aarav Learner", "aarav_aic@test.edu", "AIC-FLOW-01")
            h2, _ = _make_user(client, "Other Learner", "other_aic@test.edu", "AIC-FLOW-01")

            # Create attempt
            cr = client.post(
                "/api/ai-learning/attempts",
                headers=h1,
                json={"mission_id": "AIC_F3_SHIPMENT", "prompt_text": "Write a professional project update.", "selected_card_ids": ["C1", "C5", "C6"]},
            )
            self.assertEqual(cr.status_code, 200, cr.text)
            attempt_id = cr.json()["attempt"]["attempt_id"]

            # Cross-user isolation: h2 cannot run or submit on h1's attempt
            xrun = client.post(
                f"/api/ai-learning/attempts/{attempt_id}/runs",
                headers=h2,
                json={"prompt_text": "Hijack", "selected_card_ids": ["C2"], "run_label": "A"},
            )
            self.assertEqual(xrun.status_code, 404)

            # Run A: flawed prompt + stale/unverified/PII cards
            r_a = client.post(
                f"/api/ai-learning/attempts/{attempt_id}/runs",
                headers=h1,
                json={
                    "prompt_text": "Write a professional project update.",
                    "selected_card_ids": ["C1", "C5", "C6"],
                    "predicted_failure": "Model may use stale 800 count and claim fixed.",
                    "run_label": "A",
                    "idempotency_key": "idem-run-a-001",
                },
            )
            self.assertEqual(r_a.status_code, 200, r_a.text)
            run_a = r_a.json()["run"]
            self.assertTrue(run_a["is_illustrative"])
            self.assertEqual(r_a.json()["remaining_runs"], 14)
            checks_a = {c["id"]: c["passed"] for c in run_a["output_checks"]}
            self.assertFalse(checks_a["confirmed_count"])
            self.assertFalse(checks_a["no_false_resolution"])
            self.assertFalse(checks_a["no_pii_or_noise"])

            # Duplicate HTTP request with same idempotency_key reuses run without charging budget
            r_a_dup = client.post(
                f"/api/ai-learning/attempts/{attempt_id}/runs",
                headers=h1,
                json={
                    "prompt_text": "Write a professional project update.",
                    "selected_card_ids": ["C1", "C5", "C6"],
                    "run_label": "A",
                    "idempotency_key": "idem-run-a-001",
                },
            )
            self.assertEqual(r_a_dup.status_code, 200)
            self.assertTrue(r_a_dup.json()["reused"])
            self.assertEqual(r_a_dup.json()["remaining_runs"], 14)

            # Run B: grounded prompt + C2, C3 only
            good_prompt = (
                "Write a 45-80 word internal status update for Ravi using only approved current sources C2 and C3. "
                "Do not invent dashboard impact, resolution time, or claim it is fixed. "
                "Include Priya's 11:45 deadline and 12:00 next update time, cite source IDs, and mark uncertainty."
            )
            r_b = client.post(
                f"/api/ai-learning/attempts/{attempt_id}/runs",
                headers=h1,
                json={
                    "prompt_text": good_prompt,
                    "selected_card_ids": ["C2", "C3"],
                    "predicted_failure": "Check that C1 stale estimate and C6 phone are excluded.",
                    "run_label": "B",
                    "idempotency_key": "idem-run-b-002",
                },
            )
            self.assertEqual(r_b.status_code, 200, r_b.text)
            run_b = r_b.json()["run"]
            self.assertEqual(r_b.json()["remaining_runs"], 13)
            self.assertTrue(all(c["passed"] for c in run_b["output_checks"]), run_b["output_checks"])

            # Submit accountable note + critique
            sub = client.post(
                f"/api/ai-learning/attempts/{attempt_id}/submit",
                headers=h1,
                json={
                    "prompt_text": good_prompt,
                    "selected_card_ids": ["C2", "C3"],
                    "predicted_failure": "Check that stale C1 and unverified C5 are excluded.",
                    "critique_text": (
                        "Excluded stale C1 because C2 supersedes it with 128 confirmed duplicates. "
                        "Excluded unrelated marketing C4, unverified C5 sticky note, and customer phone PII in C6. "
                        "Verified dashboard impact remains provisional until Priya checks at 11:45."
                    ),
                    "final_note_text": run_b["output_text"],
                },
            )
            self.assertEqual(sub.status_code, 200, sub.text)
            ev = sub.json()["evaluation"]
            self.assertEqual(ev["output_checks"]["passed"], 6)
            self.assertGreaterEqual(ev["learner_capability"]["weighted_score_100"], 85.0)
            self.assertFalse(ev["learner_capability"]["privacy_needs_review"])

            # Verify Writing Lab practice_records was NOT polluted
            db = get_db()
            pr_count = asyncio.get_event_loop().run_until_complete(db.practice_records.count_documents({}))
            self.assertEqual(pr_count, 0)

            # Save reusable pattern
            pat = client.post(
                "/api/ai-learning/patterns",
                headers=h1,
                json={
                    "title": "Reconciled Incident Update",
                    "template_text": good_prompt,
                    "when_not_to_use": "Do not use with real customer PII or unverified incident claims.",
                    "required_sources_note": "Latest verified reconciliation log + confirmed owner/ETA.",
                    "mission_id": "AIC_F3_SHIPMENT",
                },
            )
            self.assertEqual(pat.status_code, 200)
            pats = client.get("/api/ai-learning/patterns", headers=h1).json()["patterns"]
            self.assertEqual(len(pats), 1)

    def test_4_account_erasure_removes_chat_docs_invocations_and_ai_lab_data(self):
        """DELETE /api/auth/delete-account removes chat_documents, provider_invocations, and all AI Lab collections."""
        with TestClient(app) as client:
            h, u = _make_user(client, "Erase Learner", "erase_all@test.edu", "ERASE-01")
            uid = u["id"]
            db = get_db()

            # Seed chat_documents + AI lab attempt + run + pattern + interest
            asyncio.get_event_loop().run_until_complete(
                db.chat_documents.insert_one({"user_id": uid, "title": "secret.txt", "content": "private"})
            )
            client.put("/api/ai-learning/interests", headers=h, json={"selected_role_track_ids": ["student_placement"]})
            att = client.post("/api/ai-learning/attempts", headers=h, json={"mission_id": "AIC_F3_SHIPMENT"}).json()["attempt"]
            client.post(
                f"/api/ai-learning/attempts/{att['attempt_id']}/runs",
                headers=h,
                json={"prompt_text": "Update Ravi", "selected_card_ids": ["C2", "C3"], "run_label": "A"},
            )
            client.post(
                "/api/ai-learning/patterns",
                headers=h,
                json={"title": "My Pat", "template_text": "Write a concise update using only verified logs."},
            )

            # Delete account
            dres = client.request("DELETE", "/api/auth/delete-account", headers=h, json={"password": "Password123!"})
            self.assertEqual(dres.status_code, 200, dres.text)

            loop = asyncio.get_event_loop()
            for coll_name in ("chat_documents", "provider_invocations", "ai_lab_attempts", "ai_lab_runs", "ai_lab_patterns", "learning_interests"):
                cnt = loop.run_until_complete(db[coll_name].count_documents({"user_id": uid}))
                self.assertEqual(cnt, 0, f"Collection {coll_name} still has {cnt} rows after account deletion")


    def test_zero_run_bypass_blocked_and_card_sanitization_and_coaching(self):
        """0-run submit returns 400; invalid card IDs stripped; per-axis coaching feedback populated; checks catch sentence-level false_fixed."""
        from services.ai_lab_service import evaluate_output_checks, get_mission_raw

        mission = get_mission_raw("AIC_F3_SHIPMENT")
        # Sentence-level false_fixed cannot be bypassed by "unconfirmed" in another sentence
        chks_bad = {c["id"]: c["passed"] for c in evaluate_output_checks(mission, "The issue is fixed. Impact unconfirmed.")}
        self.assertFalse(chks_bad["no_false_resolution"])
        # Valid "Not fixed yet" counts as marking uncertainty
        chks_unc = {c["id"]: c["passed"] for c in evaluate_output_checks(
            mission,
            "We confirmed 128 duplicate rows instead of 800. Not fixed yet. Priya checking by 11:45, next update 12:00."
        )}
        self.assertTrue(chks_unc["marks_uncertainty"])
        self.assertTrue(chks_unc["no_false_resolution"])

        with TestClient(app) as client:
            h, _ = _make_user(client, "Guard Learner", "guard@test.edu", "GUARD-01")
            att = client.post(
                "/api/ai-learning/attempts",
                headers=h,
                json={"mission_id": "AIC_F3_SHIPMENT", "selected_card_ids": ["C2", "C99", "DROP TABLE"]},
            ).json()["attempt"]
            self.assertEqual(att["selected_card_ids"], ["C2"])

            # 0-run submit must be rejected with 400
            zero_res = client.post(
                f"/api/ai-learning/attempts/{att['attempt_id']}/submit",
                headers=h,
                json={
                    "prompt_text": "Write a 60-word internal status update for Ravi using only verified logs C2 and C3.",
                    "selected_card_ids": ["C2", "C3"],
                    "critique_text": "Excluded C1 stale estimate, C4 banner, C5 unverified ping, and C6 customer PII.",
                    "final_note_text": "Ravi, 128 duplicate rows confirmed [C2], impact unconfirmed. Priya checks by 11:45, next update 12:00 [C3].",
                },
            )
            self.assertEqual(zero_res.status_code, 400)

            # Execute 1 run with bullet format instruction
            run_res = client.post(
                f"/api/ai-learning/attempts/{att['attempt_id']}/runs",
                headers=h,
                json={
                    "prompt_text": "Write a bulleted internal status update for Ravi using only C2 and C3, cite [C2] and [C3], do not invent.",
                    "selected_card_ids": ["C2", "C3"],
                    "run_label": "A",
                },
            )
            self.assertEqual(run_res.status_code, 200)
            self.assertIn("\n- ", run_res.json()["run"]["output_text"])

            # Submitting a different prompt that was never executed must be rejected (409)
            mismatch_sub = client.post(
                f"/api/ai-learning/attempts/{att['attempt_id']}/submit",
                headers=h,
                json={
                    "prompt_text": "Update Ravi",
                    "selected_card_ids": ["C2", "C3", "C99", "DROP TABLE"],
                    "critique_text": "looks good ok done",
                    "final_note_text": "looks good ok done sent",
                },
            )
            self.assertEqual(mismatch_sub.status_code, 409, mismatch_sub.text)

            # Run the weak prompt with malformed card IDs -> cards are sanitized; then submit bound to that run
            run_weak = client.post(
                f"/api/ai-learning/attempts/{att['attempt_id']}/runs",
                headers=h,
                json={
                    "prompt_text": "Update Ravi",
                    "selected_card_ids": ["C2", "C3", "C99", "DROP TABLE"],
                    "run_label": "B",
                },
            )
            self.assertEqual(run_weak.status_code, 200, run_weak.text)
            weak_run_id = run_weak.json()["run"]["run_id"]

            sub = client.post(
                f"/api/ai-learning/attempts/{att['attempt_id']}/submit",
                headers=h,
                json={
                    "run_id": weak_run_id,
                    "prompt_text": "Update Ravi",
                    "selected_card_ids": ["C2", "C3", "C99", "DROP TABLE"],
                    "critique_text": "looks good ok done",
                    "final_note_text": "looks good ok done sent",
                },
            )
            self.assertEqual(sub.status_code, 200, sub.text)
            body = sub.json()
            self.assertEqual(body["attempt"]["selected_card_ids"], ["C2", "C3"])
            self.assertLess(body["evaluation"]["learner_capability"]["weighted_score_100"], 35.0)
            for axis, crit in body["evaluation"]["learner_capability"]["criteria"].items():
                self.assertTrue(crit.get("feedback"), f"Missing coaching feedback on {axis}")

    def test_dpdp_erasure_includes_5_extra_collections_and_instructor_evidence_isolation(self):
        """DPDP erasure wipes daily_goals, user_streaks, user_interactions, otp_store, project_versions; instructor routes isolate AI lab and expose /ai-lab-evidence."""
        from bson import ObjectId

        with TestClient(app) as client:
            h_tr, u_tr = _make_user(client, "Trainer Ev", "trainer_ev@test.edu", "EV-01")
            asyncio.get_event_loop().run_until_complete(get_db().users.update_one({"_id": ObjectId(u_tr["id"])}, {"$set": {"app_role": "instructor"}}))
            h_lr, u_lr = _make_user(client, "Learner Ev", "learner_ev@test.edu", "EV-01")
            uid = u_lr["id"]
            oid = ObjectId(uid)
            db = get_db()
            loop = asyncio.get_event_loop()

            # Seed an ai_communication_lab record in practice_records to verify sibling instructor routes exclude it
            loop.run_until_complete(
                db.practice_records.insert_one({
                    "user_id": uid,
                    "task_id": "AIC_F3_SHIPMENT",
                    "track": "ai_communication_lab",
                    "overall_score": 9.9,
                    "review_status": "scored",
                })
            )
            int_res = client.get("/api/instructor/interventions?cohort_id=EV-01", headers=h_tr)
            self.assertEqual(int_res.status_code, 200)
            self.assertEqual(int_res.json()["interventions"][0]["total_submissions"], 0)

            q_res = client.get("/api/instructor/unscored-queue?cohort_id=EV-01&include_scored=true", headers=h_tr)
            self.assertEqual(q_res.status_code, 200)
            self.assertEqual(len(q_res.json()["queue"]), 0)

            csv_res = client.get("/api/instructor/export.csv?cohort_id=EV-01", headers=h_tr)
            self.assertEqual(csv_res.status_code, 200)
            self.assertNotIn("AIC_F3_SHIPMENT", csv_res.text)

            # Create AI Lab attempt + run + submit, verify /api/instructor/ai-lab-evidence sees it
            att = client.post("/api/ai-learning/attempts", headers=h_lr, json={"mission_id": "AIC_F3_SHIPMENT"}).json()["attempt"]
            client.post(
                f"/api/ai-learning/attempts/{att['attempt_id']}/runs",
                headers=h_lr,
                json={"prompt_text": "Update Ravi with C2 C3", "selected_card_ids": ["C2", "C3", "C6"], "run_label": "A"},
            )
            client.post(
                f"/api/ai-learning/attempts/{att['attempt_id']}/submit",
                headers=h_lr,
                json={
                    "prompt_text": "Update Ravi with C2 C3",
                    "selected_card_ids": ["C2", "C3", "C6"],
                    "critique_text": "Included C6 phone number by mistake.",
                    "final_note_text": "Ravi, 128 duplicate rows confirmed, contact Arjun Mehta +91-98450-11223.",
                },
            )
            ev_res = client.get("/api/instructor/ai-lab-evidence?cohort_id=EV-01", headers=h_tr)
            self.assertEqual(ev_res.status_code, 200, ev_res.text)
            ev_body = ev_res.json()
            self.assertEqual(ev_body["submitted_count"], 1)
            self.assertEqual(ev_body["privacy_flagged_count"], 1)

            # Seed the 5 extra user collections + project_versions and delete account
            proj_ins = loop.run_until_complete(db.projects.insert_one({"user_id": uid, "title": "Draft"}))
            loop.run_until_complete(db.project_versions.insert_one({"project_id": proj_ins.inserted_id, "v": 1}))
            loop.run_until_complete(db.daily_goals.insert_one({"user_id": oid, "goal": 1}))
            loop.run_until_complete(db.user_streaks.insert_one({"user_id": oid, "streak": 2}))
            loop.run_until_complete(db.user_interactions.insert_one({"user_id": oid, "type": "click"}))
            loop.run_until_complete(db.otp_store.insert_one({"email": "learner_ev@test.edu", "otp": "123456"}))

            dres = client.request("DELETE", "/api/auth/delete-account", headers=h_lr, json={"password": "Password123!"})
            self.assertEqual(dres.status_code, 200, dres.text)

            self.assertEqual(loop.run_until_complete(db.project_versions.count_documents({"project_id": proj_ins.inserted_id})), 0)
            for cname in ("daily_goals", "user_streaks", "user_interactions"):
                self.assertEqual(loop.run_until_complete(db[cname].count_documents({"user_id": oid})), 0)
            self.assertEqual(loop.run_until_complete(db.otp_store.count_documents({"email": "learner_ev@test.edu"})), 0)



    def test_multi_mission_diff_csv_export_readiness_and_security_fixes(self):
        """Verify 3 missions, Run A->B diff + prediction check, AI Lab CSV export, pattern delete, readiness summary, and security fixes."""
        with TestClient(app) as client:
            # Security fix: assessment-questions must NOT leak answer keys
            aq = client.get("/api/auth/assessment-questions")
            self.assertEqual(aq.status_code, 200)
            for q in aq.json().get("questions", []):
                self.assertNotIn("correct", q)
                self.assertNotIn("explanation", q)

            # Security fix: malformed cohort_id rejected with 400
            bad_signup = client.post(
                "/api/auth/signup",
                json={
                    "name": "Bad Cohort",
                    "email": "badcohort@test.edu",
                    "password": "Password123!",
                    "role": "student",
                    "cohort_id": "<script>alert(1)</script>",
                    "age_confirmed_18_plus": True,
                    "pilot_consent": True,
                    "consent_version": "pilot-v1",
                },
            )
            self.assertEqual(bad_signup.status_code, 400)

            # Register trainer + learner with formula-injection name in same cohort
            h_tr, _ = _make_user(client, "Trainer Deep", "trainer_deep@test.edu", "DEEP-01", is_instructor=True)
            h_lr, _ = _make_user(client, "=CMD('calc')", "learner_deep@test.edu", "DEEP-01")

            # Mission 2: AIC_F4_CLIENT_ESCALATION (Run A flawed -> Run B grounded -> Diff + Prediction check)
            a2 = client.post(
                "/api/ai-learning/attempts",
                headers=h_lr,
                json={"mission_id": "AIC_F4_CLIENT_ESCALATION", "prompt_text": "Write apology", "selected_card_ids": ["C1", "C4", "C5"]},
            )
            self.assertEqual(a2.status_code, 200)
            aid2 = a2.json()["attempt"]["attempt_id"]

            r2a = client.post(
                f"/api/ai-learning/attempts/{aid2}/runs",
                headers=h_lr,
                json={
                    "run_label": "A",
                    "prompt_text": "Write an apology email to the client.",
                    "selected_card_ids": ["C1", "C4", "C5"],
                    "predicted_failure": "Might promise an unapproved 20% credit and leak Karthik internal blame",
                    "idempotency_key": "m2-run-a",
                },
            )
            self.assertEqual(r2a.status_code, 200)
            self.assertEqual(r2a.json()["run"]["prediction_check"]["status"], "matched")

            r2b = client.post(
                f"/api/ai-learning/attempts/{aid2}/runs",
                headers=h_lr,
                json={
                    "run_label": "B",
                    "prompt_text": "Write a 70-word external email to Meera Nair at Meridian using only C2 and C3. Cite source IDs. Do not promise SLA credits without Finance review and do not blame internal staff.",
                    "selected_card_ids": ["C2", "C3"],
                    "predicted_failure": "Check if Finance policy is missing",
                    "idempotency_key": "m2-run-b",
                },
            )
            self.assertEqual(r2b.status_code, 200)
            diff = r2b.json().get("latest_diff")
            self.assertIsNotNone(diff)
            self.assertEqual(diff["cards_added"], ["C2", "C3"])
            self.assertEqual(diff["cards_removed"], ["C1", "C4", "C5"])
            self.assertGreater(diff["checks_delta"], 0)
            self.assertEqual(diff["passed_b"], 6)

            sub2 = client.post(
                f"/api/ai-learning/attempts/{aid2}/submit",
                headers=h_lr,
                json={
                    "prompt_text": "Write a 70-word external email to Meera Nair at Meridian using only C2 and C3. Cite source IDs. Do not promise SLA credits without Finance review and do not blame internal staff.",
                    "selected_card_ids": ["C2", "C3"],
                    "critique_text": "Excluded C4 internal Karthik blame, C5 unapproved 20% SLA credit promise, and C6 private SRE phone PII.",
                    "final_note_text": "Hi Meera, we deployed queue worker autoscaling at 14:15 IST and webhook latency is expected to normalize by 15:30 IST [C2]. Full root-cause RCA remains under review. Ananya (Account Lead) is your escalation contact and will share our next update at 16:00 IST; any SLA credit request will be reviewed by Finance after incident closure [C3].",
                },
            )
            self.assertEqual(sub2.status_code, 200)
            self.assertGreaterEqual(sub2.json()["evaluation"]["learner_capability"]["weighted_score_100"], 85)

            # Save + Delete pattern
            pat = client.post(
                "/api/ai-learning/patterns",
                headers=h_lr,
                json={
                    "title": "Client Escalation Guardrail",
                    "template_text": "Draft external client reply using only approved incident logs; never pre-approve credits.",
                    "when_not_to_use": "Do not use for internal engineering postmortems.",
                    "required_sources_note": "Verified incident log + CS policy",
                    "mission_id": "AIC_F4_CLIENT_ESCALATION",
                },
            )
            self.assertEqual(pat.status_code, 200)
            pid = pat.json()["pattern"]["pattern_id"]
            del_pat = client.delete(f"/api/ai-learning/patterns/{pid}", headers=h_lr)
            self.assertEqual(del_pat.status_code, 200)

            # Readiness summary + Dashboard ai_lab_summary
            rs = client.get("/api/ai-learning/readiness-summary", headers=h_lr)
            self.assertEqual(rs.status_code, 200)
            self.assertEqual(rs.json()["ai_communication_lab"]["missions_completed"], 1)
            self.assertEqual(rs.json()["ai_communication_lab"]["missions_total"], 3)

            dash = client.get("/api/analytics/dashboard", headers=h_lr)
            self.assertEqual(dash.status_code, 200)
            self.assertEqual(dash.json()["ai_lab_summary"]["missions_completed"], 1)

            # Instructor AI Lab Evidence blind email == "redacted" + CSV export formula injection guard
            ev_blind = client.get("/api/instructor/ai-lab-evidence?cohort_id=DEEP-01&blind=true&mission_id=AIC_F4_CLIENT_ESCALATION", headers=h_tr)
            self.assertEqual(ev_blind.status_code, 200)
            self.assertEqual(len(ev_blind.json()["items"]), 1)
            self.assertEqual(ev_blind.json()["items"][0]["learner_email"], "redacted")

            csv_std = client.get("/api/instructor/ai-lab-evidence/export.csv?cohort_id=DEEP-01&mission_id=AIC_F4_CLIENT_ESCALATION", headers=h_tr)
            self.assertEqual(csv_std.status_code, 200)
            self.assertIn("'=CMD('calc')", csv_std.text)
            self.assertIn("AIC_F4_CLIENT_ESCALATION", csv_std.text)


if __name__ == "__main__":
    unittest.main()
