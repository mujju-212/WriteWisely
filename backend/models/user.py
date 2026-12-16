"""
models/user.py — Pydantic models for User, Auth, Profile, RBAC & Adult Pilot Consent
"""

from pydantic import BaseModel, EmailStr, Field
from typing import Optional, List
from datetime import datetime


# ─── Auth Request Models ──────────────────────────────────────

class SignupRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    email: EmailStr
    phone: str = Field(default="", max_length=20)
    password: str = Field(..., min_length=8, max_length=128)
    role: str = Field(default="student", pattern="^(student|professional|writer|teacher|other)$")
    age_confirmed_18_plus: bool = Field(
        ...,
        description="Required adult-only (18+) confirmation per pilot terms and DPDP policy.",
    )
    pilot_consent: bool = Field(
        ...,
        description="Explicit acknowledgement of pilot privacy & no-training-on-drafts notice.",
    )
    consent_version: str = Field(default="pilot-v1", max_length=32)
    cohort_id: Optional[str] = Field(default=None, max_length=64)
    instructor_invite_code: Optional[str] = Field(default=None, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    next_url: Optional[str] = Field(default=None, max_length=512)


class OtpVerifyRequest(BaseModel):
    email: EmailStr
    otp: str = Field(..., min_length=6, max_length=6)


class ResendOtpRequest(BaseModel):
    email: EmailStr


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    email: EmailStr
    otp: str = Field(..., min_length=6, max_length=6)
    new_password: str = Field(..., min_length=8, max_length=128)


class ConfirmConsentRequest(BaseModel):
    age_confirmed_18_plus: bool
    pilot_consent: bool
    consent_version: str = Field(default="pilot_v1", max_length=32)


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=8, max_length=128)


class UpdateProfileRequest(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    role: Optional[str] = None


class DeleteAccountRequest(BaseModel):
    password: str


# ─── Assessment Models ────────────────────────────────────────

class AssessmentAnswer(BaseModel):
    question_id: str
    selected: int


class SubmitAssessmentRequest(BaseModel):
    answers: List[AssessmentAnswer]


# ─── User Profile (embedded in user document) ────────────────

class UserProfile(BaseModel):
    current_level: int = 1
    assessment_score: int = 0
    strengths: List[str] = []
    weaknesses: List[str] = []
    total_credits: int = 0
    current_streak: int = 0
    best_streak: int = 0
    rank: str = "Beginner Writer"
    last_active: Optional[datetime] = None


class UserSettings(BaseModel):
    theme: str = "light"
    font_size: str = "medium"
    notifications_enabled: bool = True
    email_notifications: bool = True
    reminder_time: str = "09:00"
    language: str = "en"


# ─── Response Models ──────────────────────────────────────────

class UserResponse(BaseModel):
    id: str
    name: str
    email: str
    phone: str
    role: str
    app_role: str = "learner"
    cohort_id: str = "default-pilot"
    age_confirmed_18_plus: bool = True
    email_verified: bool
    profile: UserProfile
    settings: UserSettings
    created_at: datetime


class AuthResponse(BaseModel):
    token: str
    user: UserResponse
    redirect_to: str = "/lab"


class MessageResponse(BaseModel):
    message: str


class AssessmentResult(BaseModel):
    level: str
    level_number: int
    score: int
    total: int
    strengths: List[str]
    weaknesses: List[str]
