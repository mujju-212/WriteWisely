"""
tests/test_phase2_hardening.py — Phase 2 Production Hardening & 30-Level Curriculum Tests

Verifies:
1. Zero-CDN frontend build & strict Content-Security-Policy (including on 429 responses).
2. Distributed Redis sliding-window rate limiter (mocked async Redis pipeline + zrem + zrange)
   and automatic circuit-breaker fallback to in-memory sliding window.
3. Full 30-level Learning Hub curriculum (level_01..30.json, quiz_01..30.json, and live API).
"""

import json
import os
import sys
import time
import unittest
from pathlib import Path

# Configure safe test environment before importing app modules
os.environ.setdefault("APP_ENV", "development")
os.environ.setdefault("USE_IN_MEMORY_DB", "true")
os.environ.setdefault("JWT_SECRET", "test-secret-key-for-phase2-hardening-suite-32chars")
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")
os.environ.setdefault("ALLOW_OTP_DEV_FALLBACK", "true")

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi import FastAPI
from fastapi.testclient import TestClient

from middleware.security import (
    DEFAULT_CSP,
    RateLimitMiddleware,
    RedisSlidingWindowStore,
    SecurityHeadersMiddleware,
)


class FakeRedisPipeline:
    """In-memory mock of redis.asyncio pipeline(transaction=True) for ZSET sliding-window tests."""

    def __init__(self, store: "FakeAsyncRedis"):
        self.store = store
        self.commands = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    def zremrangebyscore(self, key, min_score, max_score):
        self.commands.append(("zremrangebyscore", key, min_score, max_score))
        return self

    def zadd(self, key, mapping):
        self.commands.append(("zadd", key, mapping))
        return self

    def zcard(self, key):
        self.commands.append(("zcard", key))
        return self

    def expire(self, key, ttl):
        self.commands.append(("expire", key, ttl))
        return self

    async def execute(self):
        if self.store.fail_next:
            raise ConnectionError("Simulated Redis connection refused")
        results = []
        for cmd in self.commands:
            op = cmd[0]
            self.store.recorded_ops.append(op)
            if op == "zremrangebyscore":
                _, key, min_s, max_s = cmd
                bucket = self.store.zsets.setdefault(key, {})
                to_del = [m for m, s in bucket.items() if min_s <= s <= max_s]
                for m in to_del:
                    del bucket[m]
                results.append(len(to_del))
            elif op == "zadd":
                _, key, mapping = cmd
                bucket = self.store.zsets.setdefault(key, {})
                bucket.update(mapping)
                results.append(len(mapping))
            elif op == "zcard":
                _, key = cmd
                results.append(len(self.store.zsets.get(key, {})))
            elif op == "expire":
                _, key, ttl = cmd
                self.store.ttls[key] = ttl
                results.append(True)
        return results


class FakeAsyncRedis:
    """Mock redis.asyncio.Redis supporting pipeline(), zrem(), zrange(), and failure injection."""

    def __init__(self):
        self.zsets = {}
        self.ttls = {}
        self.recorded_ops = []
        self.fail_next = False
        self.pipeline_calls = 0

    def pipeline(self, transaction=True):
        self.pipeline_calls += 1
        return FakeRedisPipeline(self)

    async def zrem(self, key, member):
        self.recorded_ops.append("zrem")
        bucket = self.zsets.get(key, {})
        return 1 if bucket.pop(member, None) is not None else 0

    async def zrange(self, key, start, end, withscores=False):
        self.recorded_ops.append("zrange")
        bucket = self.zsets.get(key, {})
        ordered = sorted(bucket.items(), key=lambda kv: kv[1])
        sliced = ordered[start : (end + 1 if end >= 0 else None)]
        return sliced if withscores else [m for m, _ in sliced]


def _make_rate_limited_app(**rl_kwargs) -> FastAPI:
    app = FastAPI()
    app.add_middleware(RateLimitMiddleware, **rl_kwargs)
    app.add_middleware(SecurityHeadersMiddleware, is_production=True)

    @app.get("/health/ready")
    async def ready():
        return {"status": "ready"}

    @app.post("/api/auth/login")
    async def login():
        return {"ok": True}

    @app.post("/api/chat")
    async def chat():
        return {"ok": True}

    @app.get("/api/items")
    async def items():
        return {"ok": True}

    return app


class TestZeroCdnAndCsp(unittest.TestCase):
    def test_frontend_index_has_no_external_tailwind_or_fontawesome_cdn(self):
        index_html = (REPO_DIR / "frontend" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("cdn.tailwindcss.com", index_html)
        self.assertNotIn("cdnjs.cloudflare.com", index_html)
        self.assertTrue((REPO_DIR / "frontend" / "tailwind.config.js").exists())
        self.assertTrue((REPO_DIR / "frontend" / "postcss.config.js").exists())

    def test_strict_csp_and_security_headers_on_ok_and_429(self):
        app = _make_rate_limited_app(enabled=True, auth_rpm=1, ai_rpm=5, default_rpm=5)
        client = TestClient(app)

        r1 = client.post("/api/auth/login")
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.headers.get("Content-Security-Policy"), DEFAULT_CSP)
        self.assertIn("script-src 'self'", r1.headers.get("Content-Security-Policy", ""))
        self.assertEqual(r1.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(r1.headers.get("X-Frame-Options"), "DENY")
        self.assertIn("max-age=31536000", r1.headers.get("Strict-Transport-Security", ""))

        # Second call hits 429 — must STILL carry security headers & CSP
        r2 = client.post("/api/auth/login")
        self.assertEqual(r2.status_code, 429)
        self.assertEqual(r2.headers.get("Content-Security-Policy"), DEFAULT_CSP)
        self.assertEqual(r2.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(r2.headers.get("X-RateLimit-Remaining"), "0")
        self.assertGreaterEqual(int(r2.headers.get("Retry-After", "0")), 1)


class TestDistributedRateLimiter(unittest.TestCase):
    def test_in_memory_tier_isolation_headers_and_exempt_paths(self):
        app = _make_rate_limited_app(enabled=True, auth_rpm=2, ai_rpm=1, default_rpm=2)
        client = TestClient(app)

        # Health readiness endpoint is exempt even under low limits
        for _ in range(5):
            self.assertEqual(client.get("/health/ready").status_code, 200)

        # Auth tier allows 2, blocks 3rd
        r1 = client.post("/api/auth/login")
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.headers["X-RateLimit-Limit"], "2")
        self.assertEqual(r1.headers["X-RateLimit-Remaining"], "1")
        self.assertTrue(r1.headers["X-RateLimit-Reset"].isdigit())

        r2 = client.post("/api/auth/login")
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.headers["X-RateLimit-Remaining"], "0")

        r3 = client.post("/api/auth/login")
        self.assertEqual(r3.status_code, 429)
        self.assertGreaterEqual(int(r3.headers["Retry-After"]), 1)

        # AI tier has an independent bucket (still allows 1)
        self.assertEqual(client.post("/api/chat").status_code, 200)
        self.assertEqual(client.post("/api/chat").status_code, 429)

    def test_trust_proxy_headers_toggle(self):
        app_untrusted = _make_rate_limited_app(
            enabled=True, auth_rpm=1, trust_proxy_headers=False
        )
        c1 = TestClient(app_untrusted)
        self.assertEqual(
            c1.post("/api/auth/login", headers={"X-Forwarded-For": "1.1.1.1"}).status_code, 200
        )
        # Spoofed X-Forwarded-For is ignored when trust_proxy_headers=False
        self.assertEqual(
            c1.post("/api/auth/login", headers={"X-Forwarded-For": "2.2.2.2"}).status_code, 429
        )

        app_trusted = _make_rate_limited_app(enabled=True, auth_rpm=1, trust_proxy_headers=True)
        c2 = TestClient(app_trusted)
        self.assertEqual(
            c2.post("/api/auth/login", headers={"X-Forwarded-For": "1.1.1.1"}).status_code, 200
        )
        self.assertEqual(
            c2.post("/api/auth/login", headers={"X-Forwarded-For": "2.2.2.2"}).status_code, 200
        )

    def test_redis_backend_atomic_zset_and_zrem_on_deny(self):
        fake_redis = FakeAsyncRedis()
        store = RedisSlidingWindowStore(key_prefix="ww:rl", client=fake_redis)
        app = _make_rate_limited_app(enabled=True, auth_rpm=2, redis_store=store)
        client = TestClient(app)

        r1 = client.post("/api/auth/login", headers={"X-Forwarded-For": "203.0.113.10"})
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.headers["X-RateLimit-Remaining"], "1")

        r2 = client.post("/api/auth/login", headers={"X-Forwarded-For": "203.0.113.10"})
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.headers["X-RateLimit-Remaining"], "0")

        r3 = client.post("/api/auth/login", headers={"X-Forwarded-For": "203.0.113.10"})
        self.assertEqual(r3.status_code, 429)
        self.assertGreaterEqual(int(r3.headers["Retry-After"]), 1)

        # Verify Redis key format, atomic ZSET commands, TTL, and zrem cleanup on deny
        expected_key = "ww:rl:auth:203.0.113.10"
        self.assertIn(expected_key, fake_redis.zsets)
        self.assertEqual(len(fake_redis.zsets[expected_key]), 2)  # 3rd denied request removed via zrem
        self.assertEqual(fake_redis.ttls[expected_key], 61)
        for op in ("zremrangebyscore", "zadd", "zcard", "expire", "zrem", "zrange"):
            self.assertIn(op, fake_redis.recorded_ops)

    def test_redis_failure_falls_back_to_memory_with_cooldown_and_recovers(self):
        fake_redis = FakeAsyncRedis()
        fake_redis.fail_next = True
        store = RedisSlidingWindowStore(
            key_prefix="ww:rl", cooldown_seconds=1.0, client=fake_redis
        )
        app = _make_rate_limited_app(enabled=True, auth_rpm=2, redis_store=store)
        client = TestClient(app)

        # 1st call fails Redis -> trips circuit breaker -> falls back to memory (allowed)
        r1 = client.post("/api/auth/login", headers={"X-Forwarded-For": "198.51.100.5"})
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(fake_redis.pipeline_calls, 1)

        # 2nd call during cooldown skips Redis entirely -> served by memory (allowed)
        r2 = client.post("/api/auth/login", headers={"X-Forwarded-For": "198.51.100.5"})
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(fake_redis.pipeline_calls, 1)

        # 3rd call during cooldown -> memory enforces 429!
        r3 = client.post("/api/auth/login", headers={"X-Forwarded-For": "198.51.100.5"})
        self.assertEqual(r3.status_code, 429)
        self.assertEqual(fake_redis.pipeline_calls, 1)

        # Simulate cooldown expiry & Redis recovery
        store._unavailable_until = time.monotonic() - 1.0
        fake_redis.fail_next = False
        r4 = client.post("/api/auth/login", headers={"X-Forwarded-For": "198.51.100.5"})
        self.assertEqual(r4.status_code, 200)
        self.assertEqual(fake_redis.pipeline_calls, 2)


class TestThirtyLevelCurriculum(unittest.TestCase):
    def test_all_30_lesson_and_quiz_json_files_valid(self):
        lessons_dir = BACKEND_DIR / "data" / "lessons"
        quizzes_dir = BACKEND_DIR / "data" / "quizzes"

        for lvl in range(1, 31):
            lpath = lessons_dir / f"level_{lvl:02d}.json"
            qpath = quizzes_dir / f"quiz_{lvl:02d}.json"
            self.assertTrue(lpath.exists(), f"Missing {lpath.name}")
            self.assertTrue(qpath.exists(), f"Missing {qpath.name}")

            lesson = json.loads(lpath.read_text(encoding="utf-8"))
            quiz = json.loads(qpath.read_text(encoding="utf-8"))

            self.assertEqual(lesson["level"], lvl)
            self.assertTrue(lesson["title"].strip())
            self.assertTrue(lesson["topic"].strip())
            expected_cat = "beginner" if lvl <= 10 else ("intermediate" if lvl <= 20 else "advanced")
            self.assertEqual(lesson["category"], expected_cat, f"Category mismatch on level {lvl}")
            self.assertGreaterEqual(len(lesson.get("sections", [])), 2)
            self.assertIn("assignment", lesson)
            self.assertGreaterEqual(len(lesson["assignment"].get("tasks", [])), 1)

            # For all new levels 6-30, verify every section matches Lesson.jsx rendered shapes
            if lvl >= 6:
                for sec in lesson["sections"]:
                    has_rendered_shape = any(
                        k in sec for k in ("body", "sub_rules", "groups", "examples_double", "drop_e_rule")
                    )
                    self.assertTrue(
                        has_rendered_shape, f"Level {lvl} section {sec.get('id')} lacks rendered key"
                    )

            questions = quiz.get("questions", [])
            self.assertEqual(len(questions), 10, f"Quiz {lvl} should have 10 questions")
            seen_ids = set()
            for q_item in questions:
                self.assertNotIn(q_item["id"], seen_ids)
                seen_ids.add(q_item["id"])
                self.assertTrue(q_item["question"].strip())
                self.assertEqual(len(q_item["options"]), 4)
                self.assertIn(q_item["correct"], (0, 1, 2, 3))
                self.assertTrue(q_item.get("explanation", "").strip())

    def test_learning_api_serves_all_30_levels_without_coming_soon(self):
        import main
        from unittest.mock import patch

        captured = {}

        async def _capture_otp(email_addr, otp_code, *args, **kwargs):
            captured["otp"] = otp_code
            return {"sent": True, "mode": "test"}

        with patch("routes.auth.send_otp_email", side_effect=_capture_otp):
            with TestClient(main.app) as client:
                # Register a fresh student in the in-memory DB
                email = f"phase2_student_{int(time.time() * 1000)}@example.com"
                r_reg = client.post(
                    "/api/auth/signup",
                    json={
                        "name": "Phase Two Student",
                        "email": email,
                        "password": "StrongPassword123!",
                        "age_confirmed_18_plus": True,
                        "pilot_consent": True,
                    },
                )
                self.assertEqual(r_reg.status_code, 200, r_reg.text)
                otp = captured.get("otp")
                self.assertTrue(otp, "OTP should have been captured")
                r_ver = client.post("/api/auth/verify-otp", json={"email": email, "otp": otp})
                self.assertEqual(r_ver.status_code, 200, r_ver.text)
                token = r_ver.json().get("token") or r_ver.json().get("access_token")
                headers = {"Authorization": f"Bearer {token}"}

                # Check GET /api/learning/levels returns 30 levels with has_content=True
                r_lvls = client.get("/api/learning/levels", headers=headers)
                self.assertEqual(r_lvls.status_code, 200, r_lvls.text)
                levels = r_lvls.json()["levels"]
                self.assertEqual(len(levels), 30)
                self.assertTrue(all(l["has_content"] is True for l in levels))
                self.assertTrue(all(l["status"] != "coming_soon" for l in levels))

                # Locked level 6 must be rejected with 403 for a Level 1 learner
                r_locked = client.get("/api/learning/levels/6", headers=headers)
                self.assertEqual(r_locked.status_code, 403)

                # Unlock all 30 levels for curriculum spot-check
                import asyncio as _aio
                from config import get_db as _get_db
                _aio.run(_get_db().users.update_one({"email": email}, {"$set": {"profile.current_level": 30}}))

                # Spot-check beginner (6), intermediate (18), and advanced capstone (30)
                for lvl_id in (6, 18, 30):
                    r_one = client.get(f"/api/learning/levels/{lvl_id}", headers=headers)
                    self.assertEqual(r_one.status_code, 200, f"Level {lvl_id}: {r_one.text}")
                    payload = r_one.json()
                    self.assertEqual(payload["lesson"]["level"], lvl_id)
                    self.assertEqual(len(payload["quiz"]["questions"]), 10)
                    # Answer keys must be stripped on GET
                    for q in payload["quiz"]["questions"]:
                        self.assertNotIn("correct", q)
                        self.assertNotIn("explanation", q)

if __name__ == "__main__":
    unittest.main(verbosity=2)
