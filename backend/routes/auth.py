import hashlib
"""
routes/auth.py — Hardened Authentication, RBAC Provisioning, Adult Consent & User Routes
"""

from fastapi import APIRouter, HTTPException, Depends
from bson import ObjectId
from datetime import datetime
import json
import re
from pathlib import Path

from config import (
    get_db,
    hash_password,
    verify_password,
    create_jwt_token,
    generate_session_id,
    INSTRUCTOR_INVITE_CODE, ALLOW_GLOBAL_INSTRUCTOR_INVITE_CODE,
    PILOT_MAX_SEATS_PER_COHORT,
)
from middleware.auth_middleware import get_current_user
from services.email_service import generate_otp, save_otp, verify_otp as verify_otp_db, send_otp_email
from services.pattern_service import update_streak
from services.secrets_manager import constant_time_compare, sanitize_redirect_url
from models.user import (
    SignupRequest, LoginRequest, OtpVerifyRequest, ResendOtpRequest,
    ForgotPasswordRequest, ResetPasswordRequest, ChangePasswordRequest,
    ConfirmConsentRequest,
    UpdateProfileRequest, DeleteAccountRequest, SubmitAssessmentRequest,
    UserProfile, UserSettings,
)

router = APIRouter()
_ASSESSMENT_PATH = Path(__file__).resolve().parent.parent / "data" / "assessment_questions.json"
_ASSESSMENT_CACHE = None


def _load_assessment_questions() -> dict:
    global _ASSESSMENT_CACHE
    if _ASSESSMENT_CACHE is None:
        with open(_ASSESSMENT_PATH, "r", encoding="utf-8") as f:
            _ASSESSMENT_CACHE = json.load(f)
    return _ASSESSMENT_CACHE


def _normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def _default_redirect_for_role(app_role: str) -> str:
    return "/instructor" if (app_role or "").lower() in {"instructor", "admin"} else "/lab"


# ─── Signup ───────────────────────────────────────────────────
@router.post("/signup")
async def signup(data: SignupRequest):
    db = get_db()
    email = _normalize_email(data.email)

    if not data.age_confirmed_18_plus:
        raise HTTPException(
            status_code=400,
            detail="WriteWisely Placement Lab is currently available to adult learners (18+) only.",
        )
    if not data.pilot_consent:
        raise HTTPException(
            status_code=400,
            detail="Please acknowledge the pilot privacy notice before creating an account.",
        )

    existing = await db.users.find_one({"email": email})
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    raw_cohort = (data.cohort_id or "default-pilot").strip()[:64] or "default-pilot"
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", raw_cohort):
        raise HTTPException(
            status_code=400,
            detail="Cohort ID must contain only letters, numbers, dots, underscores, or hyphens.",
        )
    cohort_id = raw_cohort

    # Never allow self-escalation to instructor/admin without a valid scoped invite token
    app_role = "learner"
    redeemed_invite_id = None
    if data.instructor_invite_code:
        raw_code = data.instructor_invite_code.strip()
        code_hash = hashlib.sha256(raw_code.encode("utf-8")).hexdigest()
        now_utc = datetime.utcnow()
        invite_query = {
            "token_hash": code_hash,
            "used_at": None,
            "expires_at": {"$gt": now_utc},
            "$or": [{"target_email": None}, {"target_email": ""}, {"target_email": email}],
        }
        scoped_invite = await db.instructor_invites.find_one_and_update(
            invite_query,
            {"$set": {"used_at": now_utc, "used_by": email}},
        )
        if scoped_invite:
            app_role = "instructor"
            cohort_id = scoped_invite["cohort_id"]
            redeemed_invite_id = scoped_invite["_id"]
        elif (
            ALLOW_GLOBAL_INSTRUCTOR_INVITE_CODE
            and INSTRUCTOR_INVITE_CODE
            and constant_time_compare(raw_code, INSTRUCTOR_INVITE_CODE)
        ):
            app_role = "instructor"
        else:
            raise HTTPException(status_code=403, detail="Invalid or expired instructor invite code.")

    if app_role == "learner" and PILOT_MAX_SEATS_PER_COHORT > 0:
        cohort_learner_count = await db.users.count_documents({
            "cohort_id": cohort_id,
            "app_role": "learner",
        })
        if cohort_learner_count >= PILOT_MAX_SEATS_PER_COHORT:
            raise HTTPException(
                status_code=403,
                detail=f"This pilot cohort ({cohort_id}) has reached its {PILOT_MAX_SEATS_PER_COHORT}-learner seat limit.",
            )

    now = datetime.utcnow()

    user_doc = {
        "name": data.name.strip(),
        "email": email,
        "phone": (data.phone or "").strip(),
        "password_hash": hash_password(data.password),
        "role": data.role,          # Occupation descriptor (student, professional, etc.)
        "app_role": app_role,       # Authoritative RBAC role (learner | instructor | admin)
        "cohort_id": cohort_id,
        "age_confirmed_18_plus": True,
        "pilot_consent": True,
        "consent_version": data.consent_version,
        "consented_at": now,
        "email_verified": False,
        "created_at": now,
        "last_login": None,
        "profile": UserProfile().model_dump(),
        "settings": UserSettings().model_dump(),
    }

    inserted = await db.users.insert_one(user_doc)

    otp = generate_otp()
    await save_otp(email, otp, "signup")
    sent = await send_otp_email(email, otp, "signup")
    if not sent:
        await db.users.delete_one({"_id": inserted.inserted_id})
        if redeemed_invite_id is not None:
            await db.instructor_invites.update_one(
                {"_id": redeemed_invite_id},
                {"$set": {"used_at": None, "used_by": None}},
            )
        raise HTTPException(status_code=500, detail="Failed to send OTP email. Please try again.")

    return {"message": "Signup successful! OTP sent to your email."}


# ─── Verify OTP ───────────────────────────────────────────────
@router.post("/verify-otp")
async def verify_otp_endpoint(data: OtpVerifyRequest):
    db = get_db()
    email = _normalize_email(data.email)

    is_valid = await verify_otp_db(email, data.otp, "signup")
    if not is_valid:
        raise HTTPException(status_code=400, detail="Invalid or expired OTP")

    session_id = generate_session_id()
    await db.users.update_one(
        {"email": email},
        {"$set": {"email_verified": True, "active_session_id": session_id}},
    )

    user = await db.users.find_one({"email": email})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    app_role = user.get("app_role", "learner")
    cohort_id = user.get("cohort_id", "default-pilot")
    token = create_jwt_token(str(user["_id"]), session_id, app_role=app_role, cohort_id=cohort_id)

    return {
        "token": token,
        "user": _format_user(user),
        "redirect_to": _default_redirect_for_role(app_role),
        "message": "Email verified successfully!",
    }


# ─── Resend OTP ───────────────────────────────────────────────
@router.post("/resend-otp")
async def resend_otp(data: ResendOtpRequest):
    db = get_db()
    email = _normalize_email(data.email)

    user = await db.users.find_one({"email": email})
    if not user:
        return {"message": "If this email is registered, a verification code has been sent."}

    otp = generate_otp()
    await save_otp(email, otp, "signup")
    sent = await send_otp_email(email, otp, "signup")
    if not sent:
        raise HTTPException(status_code=500, detail="Failed to resend OTP email. Please try again.")

    return {"message": "OTP resent successfully!"}


# ─── Login ────────────────────────────────────────────────────
@router.post("/login")
async def login(data: LoginRequest):
    db = get_db()
    email = _normalize_email(data.email)

    user = await db.users.find_one({"email": email})
    if not user or not verify_password(data.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    if not user.get("email_verified", False):
        raise HTTPException(status_code=403, detail="Please verify your email first")

    session_id = generate_session_id()
    await db.users.update_one(
        {"_id": user["_id"]},
        {"$set": {"last_login": datetime.utcnow(), "active_session_id": session_id}},
    )

    await update_streak(str(user["_id"]))

    app_role = user.get("app_role", "learner")
    cohort_id = user.get("cohort_id", "default-pilot")
    token = create_jwt_token(str(user["_id"]), session_id, app_role=app_role, cohort_id=cohort_id)

    default_target = _default_redirect_for_role(app_role)
    safe_redirect = sanitize_redirect_url(data.next_url, default=default_target)
    if safe_redirect.startswith("/instructor") and app_role not in {"instructor", "admin"}:
        safe_redirect = default_target

    return {
        "token": token,
        "user": _format_user(user),
        "redirect_to": safe_redirect,
    }


@router.post("/logout")
async def logout(user=Depends(get_current_user)):
    db = get_db()
    await db.users.update_one(
        {"_id": ObjectId(user["id"])},
        {"$set": {"active_session_id": None}},
    )
    return {"message": "Logged out successfully"}


# ─── Forgot Password ─────────────────────────────────────────
@router.post("/forgot-password")
async def forgot_password(data: ForgotPasswordRequest):
    db = get_db()
    email = _normalize_email(data.email)

    user = await db.users.find_one({"email": email})
    if not user:
        return {"message": "If this email is registered, a reset code has been sent."}

    otp = generate_otp()
    await save_otp(email, otp, "forgot_password")
    await send_otp_email(email, otp, "forgot_password")

    return {"message": "If this email is registered, a reset code has been sent."}


@router.post("/verify-reset-otp")
async def verify_reset_otp(data: OtpVerifyRequest):
    """Verify forgot-password or bulk-import setup OTP before allowing password reset."""
    email = _normalize_email(data.email)
    is_valid = await verify_otp_db(email, data.otp, "forgot_password")
    if not is_valid:
        is_valid = await verify_otp_db(email, data.otp, "reset")
    if not is_valid:
        raise HTTPException(status_code=400, detail="Invalid or expired OTP")
    await save_otp(email, data.otp, "forgot_password_verified")
    return {"message": "OTP verified successfully"}


# ─── Reset Password ──────────────────────────────────────────
@router.post("/reset-password")
async def reset_password(data: ResetPasswordRequest):
    db = get_db()
    email = _normalize_email(data.email)

    is_valid = await verify_otp_db(email, data.otp, "forgot_password_verified")
    if not is_valid:
        raise HTTPException(status_code=400, detail="Invalid or expired OTP")

    await db.users.update_one(
        {"email": email},
        {
            "$set": {
                "password_hash": hash_password(data.new_password),
                "active_session_id": None,
                "must_reset_password": False,
            }
        },
    )

    return {"message": "Password reset successful! Please login with your new password."}


# ─── Confirm DPDP / Pilot Consent (First-Login Gate) ─────────
@router.post("/confirm-consent")
async def confirm_consent(data: ConfirmConsentRequest, user=Depends(get_current_user)):
    if not data.age_confirmed_18_plus:
        raise HTTPException(
            status_code=400,
            detail="WriteWisely Placement Lab is currently available to adult learners (18+) only.",
        )
    if not data.pilot_consent:
        raise HTTPException(
            status_code=400,
            detail="Please acknowledge the pilot privacy notice to continue.",
        )
    db = get_db()
    now = datetime.utcnow()
    await db.users.update_one(
        {"_id": ObjectId(user["id"])},
        {
            "$set": {
                "age_confirmed_18_plus": True,
                "pilot_consent": True,
                "consent_version": data.consent_version,
                "consented_at": now,
            }
        },
    )
    updated_user = await db.users.find_one({"_id": ObjectId(user["id"])})
    return {
        "user": _format_user(updated_user),
        "message": "Consent recorded successfully.",
    }


# ─── Get Profile ──────────────────────────────────────────────
@router.get("/profile")
async def get_profile(user=Depends(get_current_user)):
    db = get_db()
    full_user = await db.users.find_one({"_id": ObjectId(user["id"])})
    return {"user": _format_user(full_user)} if full_user else {"user": user}


# ─── Update Profile ───────────────────────────────────────────
@router.put("/profile")
async def update_profile(data: UpdateProfileRequest, user=Depends(get_current_user)):
    db = get_db()

    update_fields = {}
    if data.name is not None:
        update_fields["name"] = data.name.strip()
    if data.phone is not None:
        update_fields["phone"] = data.phone.strip()
    if data.role is not None:
        update_fields["role"] = data.role

    if update_fields:
        await db.users.update_one(
            {"_id": ObjectId(user["id"])},
            {"$set": update_fields},
        )

    updated_user = await db.users.find_one({"_id": ObjectId(user["id"])})
    return {"user": _format_user(updated_user)}


# ─── Change Password ─────────────────────────────────────────
@router.put("/change-password")
async def change_password(data: ChangePasswordRequest, user=Depends(get_current_user)):
    db = get_db()
    full_user = await db.users.find_one({"_id": ObjectId(user["id"])})
    if not full_user:
        raise HTTPException(status_code=404, detail="User not found")

    if not verify_password(data.current_password, full_user["password_hash"]):
        raise HTTPException(status_code=400, detail="Current password is incorrect")

    await db.users.update_one(
        {"_id": ObjectId(user["id"])},
        {"$set": {"password_hash": hash_password(data.new_password), "active_session_id": None}},
    )

    return {"message": "Password changed successfully!"}


# ─── Assessment Questions ────────────────────────────────────
@router.get("/assessment-questions")
async def get_assessment_questions():
    try:
        data = _load_assessment_questions()
        return {
            **data,
            "questions": [
                {k: v for k, v in q.items() if k not in {"correct", "explanation"}}
                for q in data.get("questions", [])
            ],
        }
    except FileNotFoundError:
        raise HTTPException(status_code=500, detail="Assessment questions not found")


# ─── Submit Assessment ────────────────────────────────────────
@router.post("/submit-assessment")
async def submit_assessment(data: SubmitAssessmentRequest, user=Depends(get_current_user)):
    db = get_db()

    try:
        questions_data = _load_assessment_questions()
    except FileNotFoundError:
        raise HTTPException(status_code=500, detail="Assessment questions not found")

    questions = {q["id"]: q for q in questions_data.get("questions", [])}
    seen_qids = set()
    for ans in data.answers:
        if ans.question_id in seen_qids:
            raise HTTPException(status_code=400, detail=f"Duplicate answer for question_id {ans.question_id}.")
        seen_qids.add(ans.question_id)
    expected_qids = set(questions.keys())
    if seen_qids != expected_qids:
        raise HTTPException(
            status_code=400,
            detail=f"Please answer all {len(expected_qids)} unique diagnostic questions before submitting.",
        )

    correct = 0
    total = len(expected_qids)
    strengths = []
    weaknesses = []
    category_scores = {}

    for answer in data.answers:
        q = questions.get(answer.question_id)
        if q and answer.selected == q["correct"]:
            correct += 1
            cat = q.get("category", "general")
            category_scores[cat] = category_scores.get(cat, 0) + 1
        elif q:
            cat = q.get("category", "general")
            weaknesses.append(cat)

    score_pct = (correct / total * 100) if total > 0 else 0
    if score_pct >= 70:
        level_number = 21
        level_name = "advanced"
    elif score_pct >= 40:
        level_number = 11
        level_name = "intermediate"
    else:
        level_number = 1
        level_name = "beginner"

    for cat, score in category_scores.items():
        if score > 0:
            strengths.append(cat)
    weaknesses = list(set(weaknesses))

    await db.users.update_one(
        {"_id": ObjectId(user["id"])},
        {"$set": {
            "profile.current_level": level_number,
            "profile.assessment_score": correct,
            "profile.strengths": strengths,
            "profile.weaknesses": weaknesses,
        }},
    )

    return {
        "level": level_name,
        "level_number": level_number,
        "score": correct,
        "total": total,
        "strengths": strengths,
        "weaknesses": weaknesses,
    }


# ─── Delete Account (DPDP Right to Erasure) ───────────────────
@router.delete("/delete-account")
async def delete_account(data: DeleteAccountRequest, user=Depends(get_current_user)):
    db = get_db()

    full_user = await db.users.find_one({"_id": ObjectId(user["id"])})
    if not full_user:
        raise HTTPException(status_code=404, detail="User not found")
    if not verify_password(data.password, full_user["password_hash"]):
        raise HTTPException(status_code=400, detail="Incorrect password")

    user_id = user["id"]

    await db.users.delete_one({"_id": ObjectId(user_id)})
    await db.learning_progress.delete_many({"user_id": user_id})
    await db.error_patterns.delete_many({"user_id": user_id})
    await db.practice_records.delete_many({"user_id": user_id})
    user_projects = await db.projects.find({"user_id": user_id}, {"_id": 1}).to_list(length=500)
    project_ids = [proj["_id"] for proj in user_projects]
    if project_ids:
        await db.project_versions.delete_many({"project_id": {"$in": project_ids}})
    await db.projects.delete_many({"user_id": user_id})
    await db.chat_history.delete_many({"user_id": user_id})
    await db.badges.delete_many({"user_id": user_id})
    await db.notifications.delete_many({"user_id": user_id})
    await db.daily_stats.delete_many({"user_id": user_id})
    await db.weekly_stats.delete_many({"user_id": user_id})
    await db.monthly_stats.delete_many({"user_id": user_id})
    await db.training_data.delete_many({"metadata.user_id": user_id})
    id_variants = [user_id, ObjectId(user_id)]
    await db.chat_conversations.delete_many({"user_id": {"$in": id_variants}})
    await db.chat_messages.delete_many({"user_id": {"$in": id_variants}})
    await db.chat_documents.delete_many({"user_id": {"$in": id_variants}})
    await db.mentor_interactions.delete_many({"user_id": {"$in": id_variants}})
    await db.provider_invocations.delete_many({"user_id": {"$in": id_variants}})
    await db.ai_lab_attempts.delete_many({"user_id": {"$in": id_variants}})
    await db.ai_lab_runs.delete_many({"user_id": {"$in": id_variants}})
    await db.ai_lab_patterns.delete_many({"user_id": {"$in": id_variants}})
    await db.learning_interests.delete_many({"user_id": {"$in": id_variants}})
    await db.daily_goals.delete_many({"user_id": {"$in": id_variants}})
    await db.user_streaks.delete_many({"user_id": {"$in": id_variants}})
    await db.user_interactions.delete_many({"user_id": {"$in": id_variants}})
    if full_user and full_user.get("email"):
        await db.otp_store.delete_many({"email": full_user["email"]})

    return {"message": "Account and associated writing data deleted successfully."}


# ─── Helper ───────────────────────────────────────────────────
def _format_user(user_doc: dict) -> dict:
    """Format MongoDB user document for API response (never exposes password_hash)."""
    created = user_doc.get("created_at", datetime.utcnow())
    age_ok = bool(user_doc.get("age_confirmed_18_plus", False))
    consent_ok = bool(user_doc.get("pilot_consent", False))
    return {
        "id": str(user_doc["_id"]),
        "name": user_doc["name"],
        "email": user_doc["email"],
        "phone": user_doc.get("phone", ""),
        "role": user_doc.get("role", "student"),
        "app_role": user_doc.get("app_role", "learner"),
        "cohort_id": user_doc.get("cohort_id", "default-pilot"),
        "age_confirmed_18_plus": age_ok,
        "pilot_consent": consent_ok,
        "consent_version": user_doc.get("consent_version"),
        "needs_consent": not (age_ok and consent_ok),
        "must_reset_password": bool(user_doc.get("must_reset_password", False)),
        "email_verified": user_doc.get("email_verified", False),
        "profile": user_doc.get("profile", {}),
        "settings": user_doc.get("settings", {}),
        "created_at": created.isoformat() if hasattr(created, "isoformat") else str(created),
    }
