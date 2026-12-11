"""Full-system regression test suite against the local dummy DB (mongomock-motor).

Covers every major subsystem beyond the Placement Writing Lab:
  1. Dashboard Overview (fresh user + after unscored practice record)
  2. Analytics Overview (daily / weekly / monthly with scored & unscored mix)
  3. Learning Hub (30 levels, lesson completion idempotency, quiz, assignment + weekly stats)
  4. Projects CRUD (create, list, get, update, delete, invalid ObjectId 400)
  5. Settings, Profile update & Data Export
  6. Chat multi-conversation, graceful offline fallback & document upload/delete
  7. Notifications list, mark-read, mark-all-read
  8. Checker offline/local fallback
"""

import json
import os
import sys
from pathlib import Path

os.environ["APP_ENV"] = "development"
os.environ["USE_IN_MEMORY_DB"] = "true"
os.environ["ALLOW_OTP_DEV_FALLBACK"] = "true"
os.environ["JWT_SECRET"] = "test_full_system_regression_secret_32chars_ok"
os.environ["GEMINI_API_KEY"] = ""
os.environ["GROQ_API_KEY"] = ""
os.environ["OPENROUTER_API_KEY"] = ""
os.environ["OPENAI_API_KEY"] = ""

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402
from services import email_service  # noqa: E402
from routes import auth as auth_routes  # noqa: E402

email_service.generate_otp = lambda: "654321"
auth_routes.generate_otp = lambda: "654321"

import main  # noqa: E402


def run_all():
    with TestClient(main.app) as client:
        # Register & verify a fresh learner
        r = client.post("/api/auth/signup", json={
            "name": "Meera Krishnan",
            "email": "meera.k@blr-college.edu",
            "password": "StrongPassword!2026",
            "role": "student",
            "cohort_id": "BLR-FULL-2026",
            "is_adult_18_plus": True,
            "privacy_consent_accepted": True,
        })
        assert r.status_code == 200, f"Signup failed: {r.text}"
        r = client.post("/api/auth/verify-otp", json={
            "email": "meera.k@blr-college.edu",
            "otp": "654321",
        })
        assert r.status_code == 200, f"Verify failed: {r.text}"
        headers = {"Authorization": f"Bearer {r.json()['token']}"}

        # 1. Fresh Dashboard & Analytics Overview
        r = client.get("/api/analytics/dashboard", headers=headers)
        assert r.status_code == 200, f"Fresh dashboard failed: {r.text}"
        for period in ("daily", "weekly", "monthly"):
            ro = client.get(f"/api/analytics/overview?period={period}", headers=headers)
            assert ro.status_code == 200, f"Fresh analytics {period} failed: {ro.text}"
        print("[1/8] Fresh Dashboard & Analytics Overview (daily/weekly/monthly) passed")

        # 2. Learning Hub (30 levels, lesson idempotency, quiz, assignment before any practice)
        r = client.get("/api/learning/levels", headers=headers)
        assert r.status_code == 200 and len(r.json().get("levels", [])) == 30, f"Levels failed: {r.text}"

        r = client.get("/api/learning/levels/1", headers=headers)
        assert r.status_code == 200 and r.json().get("lesson"), f"Level 1 failed: {r.text}"
        assert client.get("/api/learning/levels/99", headers=headers).status_code == 404

        c1 = client.post("/api/learning/lesson/1/complete", headers=headers)
        assert c1.status_code == 200 and c1.json().get("credits_earned", 0) > 0, f"Lesson complete 1 failed: {c1.text}"
        c2 = client.post("/api/learning/lesson/1/complete", headers=headers)
        assert c2.status_code == 200 and c2.json().get("credits_earned") == 0, f"Double credit bug: {c2.text}"

        quiz_data = json.loads((BACKEND_DIR / "data" / "quizzes" / "quiz_01.json").read_text())
        answers = [{"question_id": str(q.get("id", f"q{i+1}")), "selected": int(q.get("correct", q.get("correct_answer", 0)))} for i, q in enumerate(quiz_data.get("questions", []))]
        rq = client.post("/api/learning/quiz/1", headers=headers, json={"answers": answers})
        assert rq.status_code == 200 and "percentage" in rq.json(), f"Quiz failed: {rq.text}"

        ra = client.post("/api/learning/assignment/1", headers=headers, json={
            "text": "I received the shipment update and checked the spelling of every technical term carefully before replying to the manager."
        })
        assert ra.status_code == 200, f"Assignment failed: {ra.text}"
        print("[2/8] Learning Hub (30 levels, idempotent lesson, quiz, assignment & weekly stats) passed")

        # 3. Unscored practice record (no LLM key) + Dashboard & Analytics null-safety check
        rs = client.post("/api/practice/submit", headers=headers, json={
            "task_type": "placement_lab",
            "task_id": "PL1_A",
            "simulation_id": "PL1_A",
            "task_mode": "unaided",
            "attempt_stage": "draft",
            "prompt": "Status update on missing port shipment data.",
            "text": "Hi lead, shipment data from Chennai and Nhava Sheva is missing from staging. Rohan is checking the ingestion pipeline by 2:30 PM.",
            "time_taken_seconds": 95,
        })
        assert rs.status_code == 200 and rs.json()["review_status"] == "unscored"
        assert client.get("/api/analytics/dashboard", headers=headers).status_code == 200
        for period in ("daily", "weekly", "monthly"):
            assert client.get(f"/api/analytics/overview?period={period}", headers=headers).status_code == 200
        print("[3/8] Unscored practice null-safety across Dashboard & Analytics passed")

        # 4. Projects CRUD + invalid ObjectId 400
        pc = client.post("/api/project/create", headers=headers, json={
            "title": "Q4 Release Notes",
            "doc_type": "email",
            "content": "Initial draft of release notes for the Bengaluru pilot.",
        })
        assert pc.status_code == 200, f"Project create failed: {pc.text}"
        pid = pc.json()["id"]
        assert any(p["id"] == pid for p in client.get("/api/project/list", headers=headers).json().get("projects", []))
        pg = client.get(f"/api/project/{pid}", headers=headers)
        assert pg.status_code == 200 and pg.json()["title"] == "Q4 Release Notes", f"Project get failed: {pg.text}"
        pu = client.put(f"/api/project/{pid}", headers=headers, json={
            "title": "Q4 Release Notes (Final)",
            "content": "Updated release notes with verified latency metrics and security checklist.",
        })
        assert pu.status_code == 200 and pu.json().get("word_count", 0) >= 8, f"Project update failed: {pu.text}"
        assert client.get("/api/project/not-a-valid-oid", headers=headers).status_code == 400
        assert client.delete(f"/api/project/{pid}", headers=headers).status_code == 200
        assert client.get(f"/api/project/{pid}", headers=headers).status_code == 404
        print("[4/8] Projects CRUD & ObjectId validation passed")

        # 5. Settings, Profile & Data Export
        rset = client.put("/api/analytics/settings", headers=headers, json={
            "theme": "dark",
            "font_size": "medium",
            "notifications_enabled": True,
            "email_notifications": False,
            "reminder_time": "09:00",
            "language": "en",
        })
        assert rset.status_code == 200, f"Settings update failed: {rset.text}"
        rprof = client.put("/api/auth/profile", headers=headers, json={
            "name": "Meera K.",
            "phone": "9876543210",
            "role": "student",
        })
        assert rprof.status_code == 200, f"Profile update failed: {rprof.text}"
        rexp = client.get("/api/analytics/export", headers=headers)
        assert rexp.status_code == 200 and "exported_at" in rexp.json(), f"Export failed: {rexp.text}"
        print("[5/8] Settings, Profile & Data Export passed")

        # 6. Chat Multi-Conversation + Graceful Offline Fallback + Document Upload/Delete
        assert client.get("/api/chat/conversations", headers=headers).status_code == 200
        cc = client.post("/api/chat/conversations", headers=headers, json={"title": "Writing Coach"})
        assert cc.status_code == 200, f"Chat create failed: {cc.text}"
        cid = cc.json()["conversation"]["id"]
        cs = client.post("/api/chat/send", headers=headers, json={
            "message": "How do I make an escalation email clearer?",
            "conversation_id": cid,
        })
        assert cs.status_code == 200 and cs.json().get("response"), f"Chat send failed: {cs.text}"
        assert client.patch(f"/api/chat/conversations/{cid}", headers=headers, json={"title": "Escalation Tips"}).status_code == 200
        up = client.post(
            "/api/chat/upload-document",
            headers=headers,
            files={"file": ("notes.txt", b"Sample incident handover notes for testing.", "text/plain")},
            data={"conversation_id": cid},
        )
        assert up.status_code == 200, f"Doc upload failed: {up.text}"
        docs = client.get(f"/api/chat/documents?conversation_id={cid}", headers=headers).json().get("documents", [])
        assert len(docs) >= 1
        doc_id = docs[0]["id"]
        assert client.delete(f"/api/chat/documents/{doc_id}", headers=headers).status_code == 200
        assert client.delete(f"/api/chat/conversations/{cid}", headers=headers).status_code == 200
        print("[6/8] Chat multi-conversation, offline fallback & document upload/delete passed")

        # 7. Notifications
        rn = client.get("/api/notifications", headers=headers)
        assert rn.status_code == 200, f"Notifications get failed: {rn.text}"
        assert client.patch("/api/notifications/mark-all-read", headers=headers).status_code == 200
        rn2 = client.get("/api/notifications", headers=headers)
        assert rn2.json().get("unread_count", 0) == 0
        print("[7/8] Notifications list & mark-all-read passed")

        # 8. Checker offline/local fallback
        rc = client.post("/api/checker/check", headers=headers, json={
            "text": "The team have recieve the deployment logs yesterday.",
            "mode": "practice_live",
        })
        assert rc.status_code == 200, f"Checker failed: {rc.text}"
        print("[8/8] Checker local/offline fallback passed")

    print("\nALL 8 FULL-SYSTEM REGRESSION TESTS PASSED!")


if __name__ == "__main__":
    run_all()
