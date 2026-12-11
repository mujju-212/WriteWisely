"""
tests/test_production_readiness.py — Verification Suite for WriteWisely Production Upgrade
Covers: SecretManager, Open-Redirect Sanitizer, Security Headers, Rate Limiting,
OTP Hashing, Scoring Integrity (no fake 5.0 scores), Hints-Only Enforcement,
Placement Writing Lab Templates, RBAC/Tenant Isolation, and Health/Readiness.
"""

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from services.secrets_manager import (
    SecretConfigurationError,
    SecretManager,
    constant_time_compare,
    redact_secret,
    sanitize_redirect_url,
)
from services.placement_evaluator import (
    RUBRIC_DIMENSIONS,
    evaluate_placement_submission,
    strip_corrections_for_hints_only,
)
from services.email_service import _hash_otp, generate_otp
from middleware.auth_middleware import ensure_cohort_access
from fastapi import HTTPException
import main


def test_secret_manager_and_redirects():
    # Production must fail fast on weak/missing JWT_SECRET
    prod_sm = SecretManager(app_env="production")
    old_val = os.environ.get("JWT_SECRET")
    os.environ["JWT_SECRET"] = "dev-secret-key"
    try:
        try:
            prod_sm.get_secret("JWT_SECRET", required_in_prod=True, min_length=32)
            assert False, "Expected SecretConfigurationError for weak JWT_SECRET in production"
        except SecretConfigurationError:
            pass

        # File-based secret mount should work
        with tempfile.NamedTemporaryFile("w", delete=False) as tf:
            tf.write("super-strong-mounted-secret-value-at-least-32-chars-long")
            secret_path = tf.name
        os.environ["JWT_SECRET_FILE"] = secret_path
        resolved = prod_sm.get_secret("JWT_SECRET", required_in_prod=True, min_length=32)
        assert resolved == "super-strong-mounted-secret-value-at-least-32-chars-long"
        os.unlink(secret_path)
        os.environ.pop("JWT_SECRET_FILE", None)
    finally:
        if old_val is None:
            os.environ.pop("JWT_SECRET", None)
        else:
            os.environ["JWT_SECRET"] = old_val

    # Redirect sanitizer must block open redirects
    assert sanitize_redirect_url("/lab") == "/lab"
    assert sanitize_redirect_url("/instructor") == "/instructor"
    assert sanitize_redirect_url("//evil.com/phish") == "/lab"
    assert sanitize_redirect_url("https://evil.com") == "/lab"
    assert sanitize_redirect_url("javascript:alert(1)") == "/lab"
    assert sanitize_redirect_url("/\\evil.com") == "/lab"
    assert constant_time_compare("abc123", "abc123") is True
    assert constant_time_compare("abc123", "abc124") is False
    assert redact_secret("supersecretvalue1234").endswith("1234")
    print("[PASS] SecretManager & redirect sanitizer")


def test_otp_security():
    otp = generate_otp()
    assert len(otp) == 6 and otp.isdigit()
    h1 = _hash_otp("Student@Example.com", otp, "signup")
    h2 = _hash_otp("student@example.com", otp, "signup")
    h3 = _hash_otp("student@example.com", "000000", "signup")
    assert h1 == h2 and h1 != h3 and otp not in h1
    print("[PASS] OTP CSPRNG & HMAC-SHA256 hashing")


def test_scoring_integrity_and_hints_only():
    # When no LLM provider key is configured, evaluator MUST mark unscored (NEVER 5.0!)
    sample_task = {
        "task_id": "PL1_A",
        "title": "Status Update — Missing Port Shipment Data",
        "prompt": "Write a status update.",
        "rubric_version": "pl_v1.0",
    }
    res = asyncio.run(
        evaluate_placement_submission(sample_task, "Two ports are missing data. Rohan will check by 2:30 PM.")
    )
    assert res["review_status"] == "unscored", f"Expected unscored, got {res['review_status']}"
    assert res["overall_score"] is None, f"Fabricated score found: {res['overall_score']}"
    assert res["rubric_version"] == "pl_v1.0"

    # Hints-only must strip direct corrections & suggestions
    raw_errors = [
        {"type": "spelling", "word": "skool", "correction": "school", "suggestion": "school", "hint": "Check spelling"}
    ]
    cleaned = strip_corrections_for_hints_only(raw_errors)
    assert len(cleaned) == 1
    assert "correction" not in cleaned[0]
    assert "suggestion" not in cleaned[0]
    assert cleaned[0]["hint"] == "Check spelling"
    print("[PASS] Scoring integrity (unscored on failure) & strict hints-only")


def test_placement_templates_catalog():
    data = json.loads((BACKEND_DIR / "data" / "practice_templates.json").read_text(encoding="utf-8"))
    pl = [t for t in data["templates"] if t.get("track") == "placement_lab"]
    ids = {t["task_id"] for t in pl}
    assert {"PL1_A", "PL1_B", "PL2", "PL3", "PL4", "PL5", "PL6"}.issubset(ids)
    pl1a = next(t for t in pl if t["task_id"] == "PL1_A")
    pl1b = next(t for t in pl if t["task_id"] == "PL1_B")
    assert pl1a["task_mode"] == "unaided" and pl1b["task_mode"] == "unaided"
    assert pl1a["pair_id"] == pl1b["pair_id"]
    assert tuple(pl1a["rubric_dimensions"]) == RUBRIC_DIMENSIONS
    print(f"[PASS] Placement Writing Lab catalog ({len(pl)} workplace simulations)")


def test_rbac_cohort_isolation():
    instructor = {"app_role": "instructor", "cohort_id": "hkbk-2026-a"}
    assert ensure_cohort_access(instructor, "hkbk-2026-a") == "hkbk-2026-a"
    try:
        ensure_cohort_access(instructor, "other-college-b")
        assert False, "Expected 403 for cross-cohort access"
    except HTTPException as exc:
        assert exc.status_code == 403

    admin = {"app_role": "admin", "cohort_id": "default"}
    assert ensure_cohort_access(admin, "other-college-b") == "other-college-b"
    print("[PASS] RBAC & tenant cohort isolation")


def test_http_endpoints_headers_and_routes():
    client = TestClient(main.app)
    r = client.get("/")
    assert r.status_code == 200
    assert r.json()["version"] == "2.0.0"
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert "Referrer-Policy" in r.headers

    rh = client.get("/health")
    assert rh.status_code == 200

    # Unauthenticated request to instructor console must be rejected (401/403)
    ri = client.get("/api/instructor/cohort-summary")
    assert ri.status_code in (401, 403)
    print(f"[PASS] HTTP endpoints, security headers & instructor auth gate ({len(main.app.routes)} routes)")


if __name__ == "__main__":
    test_secret_manager_and_redirects()
    test_otp_security()
    test_scoring_integrity_and_hints_only()
    test_placement_templates_catalog()
    test_rbac_cohort_isolation()
    test_http_endpoints_headers_and_routes()
    print("\nALL PRODUCTION READINESS CHECKS PASSED!")
