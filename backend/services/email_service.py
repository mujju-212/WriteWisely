"""
services/email_service.py — Hardened OTP Generation, Hashed Storage & Delivery

Security improvements:
- Cryptographically secure OTP generation (secrets.randbelow)
- HMAC-SHA256 hashed OTP storage (never plaintext in MongoDB)
- Constant-time verification with max 5 attempts lockout
- Redacted logging (never prints plaintext OTPs in production)
"""

import hashlib
import hmac
import html as html_lib
import logging
import secrets
from datetime import datetime, timedelta

import httpx

from config import (
    ALLOW_OTP_DEV_FALLBACK,
    JWT_SECRET,
    MAILERSEND_API_KEY,
    SENDER_EMAIL,
    SENDER_NAME,
    get_db,
)

logger = logging.getLogger("writewisely.email")
MAILERSEND_URL = "https://api.mailersend.com/v1/email"
MAX_OTP_ATTEMPTS = 5


def _hash_otp(email: str, otp: str, purpose: str) -> str:
    msg = f"{email.strip().lower()}:{purpose}:{otp.strip()}".encode("utf-8")
    return hmac.new(JWT_SECRET.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def _redact_email(email: str) -> str:
    parts = (email or "").split("@")
    if len(parts) != 2:
        return "***"
    local = parts[0]
    prefix = local[:2] if len(local) > 2 else local[:1]
    return f"{prefix}***@{parts[1]}"


def _console_otp_fallback(email: str, otp: str, reason: str) -> bool:
    """Dev-only OTP delivery fallback (strictly disabled in production)."""
    if ALLOW_OTP_DEV_FALLBACK:
        logger.warning("[DEV OTP] reason=%s email=%s otp=%s", reason, _redact_email(email), otp)
        return True
    return False


def generate_otp() -> str:
    """Generate a cryptographically secure 6-digit OTP."""
    return f"{secrets.randbelow(900000) + 100000:06d}"


async def save_otp(email: str, otp: str, purpose: str = "signup"):
    """Save HMAC-SHA256 hashed OTP to database with 10-minute expiry and attempt counter."""
    db = get_db()
    normalized_email = (email or "").strip().lower()

    await db.otp_store.delete_many({"email": normalized_email, "purpose": purpose})

    now = datetime.utcnow()
    await db.otp_store.insert_one({
        "email": normalized_email,
        "otp_hash": _hash_otp(normalized_email, otp, purpose),
        "purpose": purpose,
        "attempts": 0,
        "created_at": now,
        "expires_at": now + timedelta(minutes=10),
    })


async def verify_otp(email: str, otp: str, purpose: str = "signup") -> bool:
    """Verify OTP with constant-time comparison and 5-attempt lockout."""
    db = get_db()
    normalized_email = (email or "").strip().lower()

    otp_doc = await db.otp_store.find_one({
        "email": normalized_email,
        "purpose": purpose,
        "expires_at": {"$gt": datetime.utcnow()},
    })
    if not otp_doc:
        return False

    attempts = int(otp_doc.get("attempts", 0))
    if attempts >= MAX_OTP_ATTEMPTS:
        await db.otp_store.delete_one({"_id": otp_doc["_id"]})
        return False

    expected_hash = otp_doc.get("otp_hash")
    candidate_hash = _hash_otp(normalized_email, otp, purpose)

    is_match = False
    if expected_hash:
        is_match = hmac.compare_digest(expected_hash, candidate_hash)
    elif otp_doc.get("otp"):
        # Legacy compatibility for any pre-existing unhashed OTP record
        is_match = hmac.compare_digest(str(otp_doc["otp"]), str(otp))

    if is_match:
        await db.otp_store.delete_one({"_id": otp_doc["_id"]})
        return True

    new_attempts = attempts + 1
    if new_attempts >= MAX_OTP_ATTEMPTS:
        await db.otp_store.delete_one({"_id": otp_doc["_id"]})
    else:
        await db.otp_store.update_one(
            {"_id": otp_doc["_id"]},
            {"$set": {"attempts": new_attempts}},
        )
    return False


async def send_otp_email(email: str, otp: str, purpose: str = "signup") -> bool:
    """Send OTP email via MailerSend API."""
    if not MAILERSEND_API_KEY:
        return _console_otp_fallback(email, otp, "missing_api_key")
    if not SENDER_EMAIL:
        return _console_otp_fallback(email, otp, "missing_sender_email")

    if purpose == "signup":
        subject = "WriteWisely — Verify your email"
        body_text = f"Welcome to WriteWisely Placement Writing Lab. Your verification code is: {otp}"
    else:
        subject = "WriteWisely — Reset your password"
        body_text = f"Your password reset code is: {otp}"

    html = f"""
    <html>
    <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; padding: 24px; background: #F7F8FA;">
        <div style="max-width: 480px; margin: 0 auto; background: #FFFFFF; padding: 32px;
                    border-radius: 8px; border: 1px solid #E2E8F0;">
            <h2 style="color: #0F172A; margin-top: 0;">WriteWisely</h2>
            <p style="color: #334155; font-size: 15px; line-height: 1.5;">{body_text}</p>
            <div style="text-align: center; margin: 28px 0;">
                <span style="font-size: 28px; font-weight: 700; letter-spacing: 6px;
                             color: #1D4ED8; background: #EFF6FF; padding: 14px 28px;
                             border-radius: 6px; border: 1px solid #BFDBFE;">{otp}</span>
            </div>
            <p style="color: #64748B; font-size: 13px;">
                This code expires in <strong>10 minutes</strong> (max {MAX_OTP_ATTEMPTS} attempts).<br>
                If you did not request this, you can safely ignore this message.
            </p>
        </div>
    </body>
    </html>
    """

    payload = {
        "from": {"email": SENDER_EMAIL, "name": SENDER_NAME},
        "to": [{"email": email, "name": email.split("@")[0]}],
        "subject": subject,
        "text": body_text,
        "html": html,
    }
    headers = {
        "Authorization": f"Bearer {MAILERSEND_API_KEY}",
        "Content-Type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(MAILERSEND_URL, json=payload, headers=headers)
            if response.status_code in (200, 202):
                logger.info("OTP email sent to %s", _redact_email(email))
                return True
            if ALLOW_OTP_DEV_FALLBACK and response.status_code == 422 and "MS42225" in (response.text or ""):
                return _console_otp_fallback(email, otp, "mailersend_trial_limit")
            logger.warning("MailerSend returned status %s for %s", response.status_code, _redact_email(email))
            return _console_otp_fallback(email, otp, f"mailersend_status_{response.status_code}")
    except Exception as exc:
        logger.warning("OTP email send failed (%s) for %s", type(exc).__name__, _redact_email(email))
        return _console_otp_fallback(email, otp, "exception")


async def _post_mailersend(
    to_email: str,
    to_name: str,
    subject: str,
    body_text: str,
    html_body: str,
) -> tuple[bool, str]:
    """Shared MailerSend POST helper. Returns (ok, failure_reason)."""
    if not MAILERSEND_API_KEY:
        return False, "missing_api_key"
    if not SENDER_EMAIL:
        return False, "missing_sender_email"

    payload = {
        "from": {"email": SENDER_EMAIL, "name": SENDER_NAME},
        "to": [{"email": to_email, "name": to_name or to_email.split("@")[0]}],
        "subject": subject,
        "text": body_text,
        "html": html_body,
    }
    headers = {
        "Authorization": f"Bearer {MAILERSEND_API_KEY}",
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(MAILERSEND_URL, json=payload, headers=headers)
            if response.status_code in (200, 202):
                return True, ""
            if ALLOW_OTP_DEV_FALLBACK and response.status_code == 422 and "MS42225" in (response.text or ""):
                return False, "mailersend_trial_limit"
            return False, f"mailersend_status_{response.status_code}"
    except Exception as exc:
        logger.warning("Email send failed (%s) for %s", type(exc).__name__, _redact_email(to_email))
        return False, "exception"


async def send_pilot_welcome_email(
    to_email: str,
    name: str,
    cohort_id: str,
    setup_otp: str,
) -> bool:
    """Send onboarding welcome email with one-time setup OTP to bulk-imported pilot learners."""
    safe_name = html_lib.escape((name or "Learner").strip())
    safe_cohort = html_lib.escape((cohort_id or "default-pilot").strip())
    subject = f"Welcome to WriteWisely — Set up your account ({cohort_id})"
    body_text = (
        f"Hi {name or 'Learner'},\n\n"
        f"Your trainer has enrolled you in the WriteWisely Placement Writing Lab cohort '{cohort_id}'.\n"
        f"Use this one-time setup code to set your password and complete first-login consent: {setup_otp}\n\n"
        f"This code expires in 10 minutes (max {MAX_OTP_ATTEMPTS} attempts)."
    )
    html_body = f"""
    <html>
    <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; padding: 24px; background: #F7F8FA;">
        <div style="max-width: 520px; margin: 0 auto; background: #FFFFFF; padding: 32px;
                    border-radius: 8px; border: 1px solid #E2E8F0;">
            <h2 style="color: #0F172A; margin-top: 0;">Welcome to WriteWisely</h2>
            <p style="color: #334155; font-size: 15px; line-height: 1.5;">
                Hi {safe_name}, your trainer has enrolled you in cohort <strong>{safe_cohort}</strong>
                for the Placement Writing Lab.
            </p>
            <p style="color: #334155; font-size: 14px; line-height: 1.5;">
                Use this one-time setup code to set your password and confirm pilot consent on first login:
            </p>
            <div style="text-align: center; margin: 24px 0;">
                <span style="font-size: 28px; font-weight: 700; letter-spacing: 6px;
                             color: #1D4ED8; background: #EFF6FF; padding: 14px 28px;
                             border-radius: 6px; border: 1px solid #BFDBFE;">{html_lib.escape(setup_otp)}</span>
            </div>
            <p style="color: #64748B; font-size: 13px;">
                This code expires in <strong>10 minutes</strong> (max {MAX_OTP_ATTEMPTS} attempts).
            </p>
        </div>
    </body>
    </html>
    """
    ok, reason = await _post_mailersend(to_email, name, subject, body_text, html_body)
    if ok:
        logger.info("Pilot welcome email sent to %s (cohort=%s)", _redact_email(to_email), cohort_id)
        return True
    return _console_otp_fallback(to_email, setup_otp, f"welcome_{reason}")


async def send_pilot_nudge_email(
    to_email: str,
    name: str,
    message: str,
    trainer_name: str,
) -> bool:
    """Send a quiet placement writing reminder email to a cohort learner."""
    safe_name = html_lib.escape((name or "Learner").strip())
    safe_trainer = html_lib.escape((trainer_name or "Your Trainer").strip())
    safe_msg = html_lib.escape((message or "").strip())
    subject = "WriteWisely — Placement Writing Lab Reminder"
    body_text = (
        f"Hi {name or 'Learner'},\n\n"
        f"{message}\n\n"
        f"— {trainer_name or 'Your Placement Writing Lab Trainer'}"
    )
    html_body = f"""
    <html>
    <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; padding: 24px; background: #F7F8FA;">
        <div style="max-width: 520px; margin: 0 auto; background: #FFFFFF; padding: 32px;
                    border-radius: 8px; border: 1px solid #E2E8F0;">
            <h2 style="color: #0F172A; margin-top: 0;">Placement Writing Lab Reminder</h2>
            <p style="color: #334155; font-size: 15px; line-height: 1.5;">Hi {safe_name},</p>
            <p style="color: #334155; font-size: 15px; line-height: 1.6;">{safe_msg}</p>
            <p style="color: #64748B; font-size: 13px; margin-top: 24px;">
                — {safe_trainer}
            </p>
        </div>
    </body>
    </html>
    """
    ok, reason = await _post_mailersend(to_email, name, subject, body_text, html_body)
    if ok:
        logger.info("Pilot nudge email sent to %s", _redact_email(to_email))
        return True
    if ALLOW_OTP_DEV_FALLBACK:
        logger.warning(
            "[DEV EMAIL] nudge reason=%s email=%s trainer=%s",
            reason, _redact_email(to_email), trainer_name,
        )
        return True
    logger.warning("Pilot nudge email skipped/failed (%s) for %s", reason, _redact_email(to_email))
    return False
