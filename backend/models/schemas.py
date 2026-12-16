"""
models/schemas.py — Pydantic models for Learning, Practice, Placement Lab, Instructor, Project, Chat, Analytics
"""

from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime


# ─── Learning Models ──────────────────────────────────────────

class QuizAnswer(BaseModel):
    question_id: str
    selected: int


class SubmitQuizRequest(BaseModel):
    answers: List[QuizAnswer]


class SubmitAssignmentRequest(BaseModel):
    text: str = Field(..., min_length=10)


class QuizResult(BaseModel):
    question_id: str
    selected: int
    correct: int
    is_correct: bool
    explanation: str


class AssignmentReview(BaseModel):
    sentence: str
    correct: bool
    error: Optional[str] = None
    explanation: Optional[str] = None


class LevelInfo(BaseModel):
    level_id: int
    title: str
    topic: str
    category: str
    status: str
    score: Optional[int] = None
    credits_earned: int = 0


# ─── Practice & Placement Writing Lab Models ─────────────────

class OriginalityTelemetry(BaseModel):
    paste_count: int = Field(default=0, ge=0, le=5000)
    large_paste_count: int = Field(default=0, ge=0, le=5000)
    pasted_chars: int = Field(default=0, ge=0, le=100000)
    typed_chars: int = Field(default=0, ge=0, le=100000)
    typed_ratio_pct: float = Field(default=100.0, ge=0.0, le=100.0)
    active_typing_seconds: int = Field(default=0, ge=0, le=86400)
    tab_blur_count: int = Field(default=0, ge=0, le=5000)


class SubmitPracticeRequest(BaseModel):
    task_id: str
    text: str = Field(..., min_length=10, max_length=12000)
    mode: str = Field(
        default="after_analysis",
        pattern="^(live|after_analysis|hints_only|unaided|full_coach)$",
    )
    attempt_number: int = Field(default=1, ge=1)
    parent_submission_id: Optional[str] = Field(default=None, max_length=64)
    attempt_stage: str = Field(default="draft", pattern="^(draft|revision)$")
    originality_telemetry: Optional[OriginalityTelemetry] = None


class InstructorOverrideRequest(BaseModel):
    overall_score: float = Field(..., ge=0.0, le=10.0)
    rubric_scores: Optional[Dict[str, float]] = None
    override_reason: str = Field(..., min_length=5, max_length=500)
    instructor_comment: str = Field(default="", max_length=1500)


class PracticeError(BaseModel):
    type: str
    subtype: Optional[str] = None
    original: str
    correction: str
    explanation: str
    position: Optional[Dict[str, int]] = None
    severity: str = "minor"


class CategoryScores(BaseModel):
    spelling: float = 0
    grammar: float = 0
    sentence_structure: float = 0
    tone: float = 0
    completeness: float = 0


class PracticeAnalysis(BaseModel):
    model_config = {"protected_namespaces": ()}
    overall_score: Optional[float] = None
    review_status: str = "scored"  # scored | unscored | instructor_verified
    rubric_version: str = "pl_v1.0"
    model_name: Optional[str] = None
    provider: Optional[str] = None
    category_scores: Dict[str, float] = Field(default_factory=dict)
    evidence_quotes: Dict[str, List[str]] = Field(default_factory=dict)
    confidence_note: Optional[str] = None
    errors: List[PracticeError] = Field(default_factory=list)
    improved_version: str = ""
    strengths: List[str] = Field(default_factory=list)
    areas_to_improve: List[str] = Field(default_factory=list)
    credits_earned: int = 0


# ─── Checker Models ──────────────────────────────────────────

class CheckTextRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=12000)
    mode: str = Field(..., pattern="^(practice_live|practice_analysis|project)$")
    context: str = "general"


class CheckError(BaseModel):
    type: str
    word: str
    hint: Optional[str] = None
    correction: Optional[str] = None
    explanation: Optional[str] = None
    position: Optional[Dict[str, int]] = None
    severity: str = "minor"
    color: str = "red"


class CheckResponse(BaseModel):
    errors: List[CheckError]
    score: Optional[float] = None
    suggestions: List[str] = []
    fallback_used: bool = False


# ─── Project Models ───────────────────────────────────────────

class CreateProjectRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    doc_type: str = Field(default="other", pattern="^(journal|research|letter|email|other)$")


class UpdateProjectRequest(BaseModel):
    content: str
    title: Optional[str] = None


class ProjectResponse(BaseModel):
    id: str
    title: str
    doc_type: str
    content: str
    word_count: int
    created_at: datetime
    updated_at: datetime


class ProjectListItem(BaseModel):
    id: str
    title: str
    doc_type: str
    word_count: int
    updated_at: datetime


# ─── Chat Models ──────────────────────────────────────────────

class SendMessageRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    document_ids: List[str] = Field(default_factory=list)
    conversation_id: Optional[str] = None
    reference_conversation_ids: Optional[List[str]] = None


class ChatMessage(BaseModel):
    role: str  # user, assistant
    content: str
    timestamp: datetime


class ChatResponse(BaseModel):
    response: str


# ─── Analytics Models ─────────────────────────────────────────

class AnalyticsStats(BaseModel):
    level: int
    total_levels: int = 30
    accuracy: float
    current_streak: int
    best_streak: int
    total_credits: int
    rank: str


class ErrorPatternItem(BaseModel):
    error_type: str
    count: int
    accuracy: float


class PerformanceMetrics(BaseModel):
    lessons_completed: int
    quizzes_passed: int
    assignments_done: int
    avg_time_per_lesson: Optional[str] = None
    practice_tasks_done: int
    avg_practice_score: float
    best_practice_score: float
    improvement_rate: Optional[str] = None


class BadgeItem(BaseModel):
    badge_id: str
    badge_name: str
    description: str
    earned_at: Optional[datetime] = None
    earned: bool = False


class AnalyticsOverview(BaseModel):
    stats: AnalyticsStats
    accuracy_graph: List[Dict[str, Any]] = []
    error_patterns: List[ErrorPatternItem] = []
    performance: PerformanceMetrics
    badges: List[BadgeItem] = []


# ─── Settings Models ──────────────────────────────────────────

class UpdateSettingsRequest(BaseModel):
    theme: Optional[str] = None
    font_size: Optional[str] = None
    notifications_enabled: Optional[bool] = None
    email_notifications: Optional[bool] = None
    reminder_time: Optional[str] = None
    language: Optional[str] = None
