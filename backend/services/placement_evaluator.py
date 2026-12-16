"""
services/placement_evaluator.py — Placement Writing Lab 5-Dimension Rubric Evaluator

Key guarantees:
1. Never fabricates a fallback score (e.g. 5.0) when evaluation fails.
2. Marks failed evaluations `review_status = "unscored"` with `overall_score = None`.
3. Records `rubric_version`, `model_name`, `provider`, `token_usage`, `confidence_note`,
   and short verbatim `evidence_quotes` per rubric dimension.
4. Respects Indian English phrasing when clear and appropriate for the workplace audience.
5. Never logs raw student draft text.
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

from services.llm_service import evaluate_rubric_llm

RUBRIC_VERSION = "pl_v1.0"
RUBRIC_DIMENSIONS = ("purpose", "accuracy", "clarity", "tone", "next_action")

_SYSTEM_PROMPT = """You are an experienced workplace communication assessor evaluating an adult engineering student's short professional message for a Placement Writing Lab in India.

Score strictly on 5 dimensions (each 0.0 to 10.0, one decimal place):
1. purpose: Does the message immediately state why it is being sent and address the right audience?
2. accuracy: Does it include all required facts accurately and avoid inventing unverified numbers, dates, or claims?
3. clarity: Is it concise, scannable, well-structured, and easy to act on without ambiguity?
4. tone: Is it professional, respectful, and appropriately calibrated? Do NOT penalize standard, clear Indian English expressions when they are polite and unambiguous.
5. next_action: Does it clearly state who owns the next step, what they will do, and by when?

Rules:
- For EVERY dimension, include 1 short verbatim quote (<= 15 words) from the learner's text as evidence, or "" if the element is missing.
- For hints_only practice mode, give guiding revision questions rather than rewriting the whole message for the student.
- Admit uncertainty honestly in confidence_note if the brief leaves room for interpretation.

Return ONLY valid JSON with this exact schema:
{
  "overall_score": 7.4,
  "rubric_scores": {
    "purpose": 8.0,
    "accuracy": 7.0,
    "clarity": 7.5,
    "tone": 8.0,
    "next_action": 6.5
  },
  "criterion_feedback": {
    "purpose": {"feedback": "...", "evidence_quote": "...", "revision_question": "..."},
    "accuracy": {"feedback": "...", "evidence_quote": "...", "revision_question": "..."},
    "clarity": {"feedback": "...", "evidence_quote": "...", "revision_question": "..."},
    "tone": {"feedback": "...", "evidence_quote": "...", "revision_question": "..."},
    "next_action": {"feedback": "...", "evidence_quote": "...", "revision_question": "..."}
  },
  "strengths": ["..."],
  "areas_to_improve": ["..."],
  "confidence_note": "Short note on certainty or what an instructor should double-check."
}"""



def _normalize_for_quote_match(text: str) -> str:
    """Normalize whitespace and smart quotes for verbatim evidence-quote verification."""
    if not text:
        return ""
    s = (
        str(text)
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2014", "-")
        .replace("\u2013", "-")
    )
    return " ".join(s.lower().split())


def _quote_occurs_in_draft(quote: str, draft_text: str) -> bool:
    """Return True iff the purported quote occurs verbatim (case/whitespace normalized) in draft_text."""
    norm_q = _normalize_for_quote_match(quote).strip("\"'.,;:")
    if len(norm_q) < 3:
        return False
    norm_d = _normalize_for_quote_match(draft_text)
    return norm_q in norm_d


def _coerce_score(val: Any) -> Optional[float]:
    try:
        num = float(val)
        if 0.0 <= num <= 10.0:
            return round(num, 1)
    except (TypeError, ValueError):
        pass
    return None


def _build_user_prompt(task: Dict[str, Any], text: str, task_mode: str) -> str:
    required_facts = task.get("required_facts") or []
    forbidden = task.get("forbidden_inventions") or []
    lines = [
        f"Task Title: {task.get('title', 'Workplace Writing Task')}",
        f"Task Mode: {task_mode}",
        f"Target Word Range: {task.get('min_words', 60)}-{task.get('max_words', 150)} words",
        f"Prompt: {task.get('prompt', '')}",
    ]
    if required_facts:
        lines.append("Required Facts to Verify:\n- " + "\n- ".join(required_facts))
    if forbidden:
        lines.append("Forbidden Inventions / Claims:\n- " + "\n- ".join(forbidden))
    lines.append(f"\nLearner Submission:\n{text}")
    return "\n".join(lines)


async def evaluate_placement_submission(
    task: Dict[str, Any],
    text: str,
    *,
    task_mode: str = "hints_only",
    local_errors: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Evaluate a Placement Writing Lab submission.
    Returns a standardized evaluation dict. On ANY LLM or schema failure,
    returns review_status="unscored" and overall_score=None (never a fake score).
    """
    rubric_version = task.get("rubric_version") or RUBRIC_VERSION
    user_prompt = _build_user_prompt(task, text, task_mode)

    llm_res = await evaluate_rubric_llm(_SYSTEM_PROMPT, user_prompt, max_tokens=1100)

    if not llm_res.get("ok") or not isinstance(llm_res.get("data"), dict):
        return {
            "review_status": "unscored",
            "overall_score": None,
            "rubric_scores": None,
            "category_scores": {},
            "criterion_feedback": {},
            "evidence_quotes": {},
            "strengths": [],
            "areas_to_improve": [],
            "confidence_note": (
                "Automated rubric evaluation could not be completed. "
                "This attempt is saved as unscored and queued for instructor review."
            ),
            "improved_version": "",
            "errors": local_errors or [],
            "rubric_version": rubric_version,
            "model_name": llm_res.get("model_name"),
            "provider": llm_res.get("provider"),
            "token_usage": llm_res.get("token_usage"),
            "evaluation_error": llm_res.get("error_code") or "evaluation_unavailable",
            "fallback_used": True,
        }

    data = llm_res["data"]
    raw_rubric = data.get("rubric_scores") or data.get("category_scores") or {}
    parsed_rubric: Dict[str, float] = {}
    for dim in RUBRIC_DIMENSIONS:
        s = _coerce_score(raw_rubric.get(dim))
        if s is not None:
            parsed_rubric[dim] = s

    # Require ALL 5 rubric dimensions to be present and numeric; refuse partial scores
    if len(parsed_rubric) < len(RUBRIC_DIMENSIONS):
        missing_dims = [d for d in RUBRIC_DIMENSIONS if d not in parsed_rubric]
        return {
            "review_status": "unscored",
            "overall_score": None,
            "rubric_scores": None,
            "category_scores": {},
            "criterion_feedback": {},
            "evidence_quotes": {},
            "strengths": [],
            "areas_to_improve": [],
            "confidence_note": (
                "Automated rubric response was missing required dimensions "
                f"({', '.join(missing_dims)}). Attempt marked unscored and queued for instructor review."
            ),
            "improved_version": "",
            "errors": local_errors or [],
            "rubric_version": rubric_version,
            "model_name": llm_res.get("model_name"),
            "provider": llm_res.get("provider"),
            "token_usage": llm_res.get("token_usage"),
            "evaluation_error": "incomplete_rubric_scores",
            "fallback_used": True,
        }

    # Deterministically compute overall score from the 5 verified dimensions
    overall = round(sum(parsed_rubric[d] for d in RUBRIC_DIMENSIONS) / len(RUBRIC_DIMENSIONS), 1)

    raw_cf = data.get("criterion_feedback") or {}
    criterion_feedback: Dict[str, Dict[str, str]] = {}
    evidence_quotes: Dict[str, List[str]] = {}
    unverified_quotes: Dict[str, str] = {}
    for dim in RUBRIC_DIMENSIONS:
        entry = raw_cf.get(dim) if isinstance(raw_cf, dict) else None
        if isinstance(entry, dict):
            quote = str(entry.get("evidence_quote") or "").strip()
            if quote and not _quote_occurs_in_draft(quote, text):
                unverified_quotes[dim] = quote
            criterion_feedback[dim] = {
                "feedback": str(entry.get("feedback") or "").strip(),
                "evidence_quote": quote,
                "revision_question": str(entry.get("revision_question") or "").strip(),
            }
            if quote:
                evidence_quotes[dim] = [quote]

    # Route unsupported / fabricated evidence quotes (or zero verified evidence) to human review
    if unverified_quotes or (not evidence_quotes):
        return {
            "review_status": "unscored",
            "overall_score": None,
            "rubric_scores": None,
            "category_scores": {},
            "criterion_feedback": {},
            "evidence_quotes": {},
            "unverified_quotes": unverified_quotes,
            "strengths": [],
            "areas_to_improve": [],
            "confidence_note": (
                "Automated rubric evidence could not be verified verbatim against the learner draft. "
                "Attempt marked unscored and queued for instructor review."
            ),
            "improved_version": "",
            "errors": local_errors or [],
            "rubric_version": rubric_version,
            "model_name": llm_res.get("model_name"),
            "provider": llm_res.get("provider"),
            "token_usage": llm_res.get("token_usage"),
            "evaluation_error": "unverified_evidence_quote",
            "fallback_used": True,
        }

    return {
        "review_status": "scored",
        "overall_score": overall,
        "rubric_scores": parsed_rubric,
        "category_scores": parsed_rubric,
        "criterion_feedback": criterion_feedback,
        "evidence_quotes": evidence_quotes,
        "strengths": [str(s) for s in (data.get("strengths") or [])][:5],
        "areas_to_improve": [str(a) for a in (data.get("areas_to_improve") or [])][:5],
        "confidence_note": str(
            data.get("confidence_note")
            or "AI-assisted rubric evaluation; an instructor can review and override any dimension."
        ),
        "improved_version": "",  # Hints-only / unaided lab never hands students a ghostwritten answer
        "errors": local_errors or [],
        "rubric_version": rubric_version,
        "model_name": llm_res.get("model_name"),
        "provider": llm_res.get("provider"),
        "token_usage": llm_res.get("token_usage"),
        "evaluation_error": None,
        "fallback_used": False,
    }


def strip_corrections_for_hints_only(errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Enforce strict Hints-Only mode: remove direct replacement text so learners
    correct their own writing using guiding questions.
    """
    hints: List[Dict[str, Any]] = []
    for err in errors or []:
        err_type = err.get("type", "grammar")
        word = err.get("word") or err.get("original") or ""
        default_question = (
            f"Check the spelling of '{word}' — does it match standard workplace usage?"
            if err_type == "spelling"
            else f"Review '{word}' in this sentence — is the tense, agreement, or phrasing clear to the reader?"
        )
        raw_hint = str(err.get("hint") or err.get("explanation") or "").strip()
        lower_hint = raw_hint.lower()
        leaks_answer = (
            not raw_hint
            or "did you mean" in lower_hint
            or "should be" in lower_hint
            or "replace with" in lower_hint
            or "change to" in lower_hint
            or "->" in raw_hint
            or "→" in raw_hint
        )
        safe_hint = default_question if leaks_answer else raw_hint
        hints.append({
            "type": err_type,
            "word": word,
            "hint": safe_hint,
            "position": err.get("position", {"start": 0, "end": 0}),
            "severity": err.get("severity", "minor"),
            "color": err.get("color", "red" if err_type == "spelling" else "yellow"),
        })
    return hints


async def run_local_grammar_offthread(text: str, *, hints_only: bool = True) -> List[Dict[str, Any]]:
    """Run local spaCy/SymSpell grammar check off the asyncio event loop."""
    from services.local_grammar_engine import get_engine

    def _sync_check() -> List[Dict[str, Any]]:
        engine = get_engine()
        res = engine.check_grammar(text, hints_only=hints_only)
        return res.get("errors", []) if isinstance(res, dict) else []

    try:
        return await asyncio.to_thread(_sync_check)
    except Exception:
        return []
