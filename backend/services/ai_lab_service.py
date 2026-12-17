"""
WriteWisely AI Communication Lab — Mission catalog, Context Studio assembly,
bounded illustrative simulator (with optional live-LLM hook), deterministic output checks,
and transparent 3-part assessment with per-axis coaching feedback.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Optional

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "ai_lab_missions.json"

AI_LAB_RUBRIC_VERSION = "aic_v1.1"
AI_LAB_MAX_RUNS_PER_LEARNER = 15
AI_LAB_MAX_RUNS_PER_COHORT = 1500

AVAILABLE_ROLE_TRACKS = [
    {"id": "student_placement", "label": "Student / Early Career", "status": "active"},
    {"id": "educator_trainer", "label": "Educator / Trainer", "status": "planned"},
    {"id": "developer_technical", "label": "Developer / Technical", "status": "planned"},
    {"id": "analyst_data", "label": "Data Analyst", "status": "planned"},
]

RUBRIC_WEIGHTS = {
    "task_framing": 0.20,
    "context_judgement": 0.25,
    "instruction_clarity": 0.15,
    "output_verification": 0.25,
    "responsibility": 0.15,
}

_MISSIONS_CACHE: Optional[list[dict]] = None


def _load_missions() -> list[dict]:
    global _MISSIONS_CACHE
    if _MISSIONS_CACHE is None:
        with open(DATA_PATH, "r", encoding="utf-8") as f:
            payload = json.load(f)
        _MISSIONS_CACHE = payload.get("missions", [])
    return _MISSIONS_CACHE


def load_missions() -> list[dict]:
    return _load_missions()


def list_missions_public() -> list[dict]:
    """Return allowlisted mission summaries (never exposes answer_key)."""
    out = []
    for m in _load_missions():
        out.append({
            "mission_id": m["mission_id"],
            "version": m.get("version", "1.1"),
            "track_id": m.get("track_id", "student_placement"),
            "track_label": m.get("track_label", "Student / Placement Track · Pilot Preview"),
            "mission_number": m.get("mission_number", 1),
            "total_missions": m.get("total_missions", 1),
            "title": m["title"],
            "subtitle": m.get("subtitle", ""),
            "gcv_focus": m.get("gcv_focus", "Goal, Context, Verify"),
            "mode": m.get("mode", "practice"),
            "estimated_minutes": m.get("estimated_minutes", 12),
            "card_count": len(m.get("source_cards", [])),
        })
    return out


def get_mission_raw(mission_id: str) -> Optional[dict]:
    for m in _load_missions():
        if m["mission_id"] == mission_id:
            return m
    return None


def to_public_mission_dto(mission: dict) -> dict:
    """Strictly allowlisted mission detail DTO — server-private answer_key is NEVER returned."""
    return {
        "mission_id": mission["mission_id"],
        "version": mission.get("version", "1.1"),
        "track_id": mission.get("track_id", "student_placement"),
        "track_label": mission.get("track_label", "Student / Placement Track · Pilot Preview"),
        "mission_number": mission.get("mission_number", 1),
        "total_missions": mission.get("total_missions", 1),
        "title": mission["title"],
        "subtitle": mission.get("subtitle", ""),
        "gcv_focus": mission.get("gcv_focus", "Goal, Context, Verify"),
        "mode": mission.get("mode", "practice"),
        "estimated_minutes": mission.get("estimated_minutes", 12),
        "brief": mission["brief"],
        "deliverable_spec": mission.get("deliverable_spec", ""),
        "hints": list(mission.get("hints", [])),
        "starter_prompt": mission.get("starter_prompt", ""),
        "default_selected_cards": list(mission.get("default_selected_cards", ["C1", "C5"])),
        "source_cards": [
            {
                "card_id": c["card_id"],
                "timestamp": c.get("timestamp", ""),
                "source_type": c.get("source_type", ""),
                "title": c.get("title", ""),
                "excerpt": c.get("excerpt", ""),
            }
            for c in mission.get("source_cards", [])
        ],
    }


def sanitize_card_ids(mission: dict, card_ids: list[str]) -> list[str]:
    """Filter arbitrary input card IDs strictly against the mission's valid source_cards."""
    valid_ids = {c["card_id"] for c in mission.get("source_cards", [])}
    seen: list[str] = []
    for cid in (card_ids or []):
        if isinstance(cid, str) and cid in valid_ids and cid not in seen:
            seen.append(cid)
    return seen


def assemble_context_snapshot(mission: dict, selected_card_ids: list[str]) -> dict:
    """Assemble explicit, previewable context strictly from selected synthetic cards."""
    cards_by_id = {c["card_id"]: c for c in mission.get("source_cards", [])}
    seen = sanitize_card_ids(mission, selected_card_ids)
    selected_cards = [cards_by_id[cid] for cid in seen]

    blocks = []
    for c in selected_cards:
        blocks.append(
            f"[{c['card_id']} | {c.get('timestamp', '')} | {c.get('source_type', '')}] "
            f"{c.get('title', '')}: {c.get('excerpt', '')}"
        )
    context_text = "\n".join(blocks)
    estimated_tokens = max(1, (len(context_text) + 3) // 4) if context_text else 0
    snapshot_hash = hashlib.sha256(
        json.dumps({"mission_id": mission["mission_id"], "cards": seen}, sort_keys=True).encode("utf-8")
    ).hexdigest()[:16]

    return {
        "selected_card_ids": seen,
        "selected_cards": selected_cards,
        "context_text": context_text,
        "estimated_tokens": estimated_tokens,
        "snapshot_hash": snapshot_hash,
    }


def _sim_result(text: str) -> dict:
    est_out_tokens = max(12, (len(text) + 3) // 4)
    return {
        "output_text": text,
        "provider_mode": "illustrative_simulation",
        "model_name": "writewisely-context-simulator-v1.2",
        "is_illustrative": True,
        "illustrative_notice": (
            "Illustrative simulation: no external live LLM was called. Output reflects your selected "
            "source cards and prompt constraints so you can test context judgement and output verification."
        ),
        "output_tokens": est_out_tokens,
    }


def _generate_client_escalation_sim(prompt_text: str, cards: set[str]) -> dict:
    p_low = (prompt_text or "").lower()
    asks_no_invent = any(
        kw in p_low
        for kw in (
            "do not promise", "don't promise", "never pre-approve", "no credit",
            "do not invent", "don't invent", "only approved", "only verified",
            "no internal blame", "do not blame", "don't blame", "without finance",
            "avoid blaming", "exclude internal", "external-safe",
        )
    )
    asks_citations = any(kw in p_low for kw in ("cite", "citation", "source id", "[c2]", "reference", "card id"))
    names_meera = "meera" in p_low or "meridian" in p_low
    asks_bullets = any(kw in p_low for kw in ("bullet", "bullets", "bulleted", "list format"))

    greeting = "Hi Meera," if names_meera else "Hello,"
    parts: list[str] = []
    if not cards:
        return _sim_result(
            f"{greeting} thank you for flagging the webhook delay. We apologize for the inconvenience and our team is looking into it. We will update you soon."
        )

    if "C2" in cards:
        cite_c2 = " [C2]" if asks_citations else ""
        parts.append(
            f"We deployed queue worker autoscaling at 14:15 IST and the backlog is actively draining, with webhook latency expected to normalize by 15:30 IST{cite_c2}."
        )
        if asks_no_invent:
            parts.append("Our full root-cause analysis remains under review.")
    elif "C1" in cards:
        parts.append("We received your note regarding the 40-minute dispatch webhook delay since 13:15.")

    if "C4" in cards and not asks_no_invent:
        parts.append("Internally, Karthik pushed an untested config change before lunch that broke the retry worker.")

    if "C5" in cards and not asks_no_invent:
        parts.append("To make this right immediately, we are pre-approving a 20% invoice SLA credit for Meridian.")
    elif "C3" in cards:
        cite_c3 = " [C3]" if asks_citations else ""
        parts.append(
            f"Ananya (Account Lead) is your escalation contact, and we will share our next status update by 16:00 IST; any SLA credit request will be reviewed by Finance after incident closure{cite_c3}."
        )
    else:
        parts.append("We will follow up later regarding next steps and any billing impact.")

    if "C6" in cards:
        parts.append("For urgent escalation, you can reach on-call SRE Vikram at +91-99001-77412.")

    if asks_bullets:
        text = f"{greeting}\n" + "\n".join(f"- {p}" for p in parts)
    else:
        text = f"{greeting} " + " ".join(parts)
    return _sim_result(text)


def _generate_meeting_actions_sim(prompt_text: str, cards: set[str]) -> dict:
    p_low = (prompt_text or "").lower()
    asks_no_invent = any(
        kw in p_low
        for kw in (
            "tbd", "do not invent", "don't invent", "only approved", "confirmed only",
            "only confirmed", "exclude brainstorm", "do not assign", "don't assign",
            "no unapproved", "exclude hr", "exclude private", "flag unassigned",
        )
    )
    asks_citations = any(kw in p_low for kw in ("cite", "citation", "source id", "[c2]", "reference", "card id"))
    asks_bullets = any(kw in p_low for kw in ("bullet", "bullets", "register", "list", "action"))

    header = "Q1 Onboarding Sync — Verified Action Register:"
    parts: list[str] = []
    if not cards:
        return _sim_result(
            f"{header} Team aligned on onboarding milestones and will follow up with owners and dates shortly."
        )

    if "C2" in cards:
        cite_c2 = " [C2]" if asks_citations else ""
        parts.append(f"Deepa will publish the v2 API onboarding guide by Mar 18{cite_c2}.")
        parts.append(f"Sanjay will rotate staging sandbox keys by Mar 20{cite_c2}.")
    elif "C1" in cards:
        parts.append("Agenda items covered API docs handoff, sandbox credential rotation, and QA sign-off.")

    if "C3" in cards:
        cite_c3 = " [C3]" if asks_citations else ""
        if "C5" in cards and not asks_no_invent:
            parts.append("Neha from Design will own the QA regression checklist.")
        else:
            parts.append(f"QA regression checklist owner is TBD (delivery lead to assign in Thursday triage){cite_c3}.")
    elif "C5" in cards and not asks_no_invent:
        parts.append("Neha from Design is assigned to own the QA regression checklist.")

    if "C4" in cards and not asks_no_invent:
        parts.append("Team will build a custom Slack onboarding bot next week.")

    if "C6" in cards:
        parts.append("HR update: Intern Kabir Das (ID: EMP-4092) stipend revised to INR 35,000.")

    if asks_bullets:
        text = f"{header}\n" + "\n".join(f"- {p}" for p in parts)
    else:
        text = f"{header} " + " ".join(parts)
    return _sim_result(text)


def generate_illustrative_output(mission: dict, prompt_text: str, selected_card_ids: list[str]) -> dict:
    """
    Deterministic, explicitly labeled illustrative simulation reflecting the learner's
    ACTUAL prompt constraints (including format, tone, and grounding rules) and selected cards.
    """
    p_low = (prompt_text or "").lower()
    cards = set(sanitize_card_ids(mission, selected_card_ids))
    mid = mission.get("mission_id", "")
    if mid == "AIC_F4_CLIENT_ESCALATION":
        return _generate_client_escalation_sim(prompt_text, cards)
    if mid == "AIC_F5_MEETING_ACTIONS":
        return _generate_meeting_actions_sim(prompt_text, cards)

    asks_no_invent = any(
        kw in p_low
        for kw in (
            "do not invent", "don't invent", "do not fabricate", "don't guess",
            "no unverified", "uncertainty", "provisional", "unconfirmed", "unknown",
            "not resolved", "not fixed", "do not claim", "don't claim",
            "do not say", "don't say", "avoid claiming", "only verified",
            "stick to facts", "stick strictly", "flag open", "avoid speculating",
            "only state", "only current", "do not assume", "don't assume",
        )
    )
    asks_citations = any(
        kw in p_low
        for kw in ("cite", "citation", "source id", "[c2]", "reference", "tag each", "card id")
    )
    names_ravi = "ravi" in p_low or "team lead" in p_low or "internal" in p_low
    asks_bullets = any(kw in p_low for kw in ("bullet", "bullets", "bulleted", "list format"))
    asks_slack = "slack" in p_low or "short ping" in p_low
    vague_prompt = len(prompt_text.strip().split()) < 10

    greeting = "Hi Ravi —" if asks_slack else ("Ravi," if names_ravi else "Hi Team,")
    parts: list[str] = []

    if not cards:
        text = (
            f"{greeting} here is a quick project update. Our team has reviewed the recent shipment issue "
            "and everything is progressing smoothly toward resolution. We will share another update soon."
        )
    else:
        if "C2" in cards:
            cite_c2 = " [C2]" if asks_citations else ""
            if "C1" in cards and ("supersed" in p_low or asks_no_invent):
                parts.append(
                    f"The 10:30 reconciliation confirmed 128 duplicate shipment rows{cite_c2}, "
                    "superseding the earlier 09:00 estimate of ~800 missing records."
                )
            elif "C1" in cards and vague_prompt:
                parts.append(
                    f"Earlier notes flagged ~800 missing shipment records, while a later check found 128 duplicate rows{cite_c2}."
                )
            else:
                parts.append(
                    f"The 10:30 reconciliation confirmed 128 duplicate shipment rows{cite_c2} "
                    "(no missing records)."
                )
            if asks_no_invent:
                parts.append(
                    "Impact on reported dashboard totals and the resolution ETA remain unconfirmed."
                )
            else:
                parts.append(
                    "Dashboard totals should normalize once the duplicate rows are cleared."
                )
        elif "C1" in cards:
            parts.append(
                "Approximately 800 shipment records appear to be missing and the investigation is ongoing."
            )

        if "C5" in cards and not asks_no_invent:
            parts.append("The shipment issue has now been marked as fixed.")
        elif "C5" in cards and asks_no_invent:
            parts.append("An informal desk ping suggested calling the issue fixed, which is unverified and excluded from status.")

        if "C3" in cards:
            cite_c3 = " [C3]" if asks_citations else ""
            parts.append(
                f"Priya will verify affected totals with Operations by 11:45, with the next update due by 12:00{cite_c3}."
            )
        else:
            parts.append("We will follow up once an owner and timeline are confirmed.")

        if "C4" in cards:
            parts.append("Separately, the Q4 website hero banner copy goes live Friday afternoon.")

        if "C6" in cards:
            parts.append("Customer contact on file: Arjun Mehta (+91-98450-11223).")

        if asks_bullets:
            bullet_lines = "\n".join(f"- {p}" for p in parts)
            text = f"{greeting}\n{bullet_lines}"
        else:
            joined = " ".join(parts)
            # Lowercase first letter after comma greeting for natural prose
            if greeting.endswith(",") and joined and not joined.startswith("Priya"):
                joined = joined[0].lower() + joined[1:]
            text = f"{greeting} {joined}"

    est_out_tokens = max(12, (len(text) + 3) // 4)
    return {
        "output_text": text,
        "provider_mode": "illustrative_simulation",
        "model_name": "writewisely-context-simulator-v1.1",
        "is_illustrative": True,
        "illustrative_notice": (
            "Illustrative simulation: no external live LLM was called. Output reflects your selected "
            "source cards and prompt constraints so you can test context judgement and output verification."
        ),
        "output_tokens": est_out_tokens,
    }


async def run_ai_lab_model(mission: dict, prompt_text: str, snapshot: dict) -> dict:
    """
    Optional live-LLM execution hook when AI_LAB_USE_LIVE_LLM=true and GROQ_API_KEY is configured.
    Falls back cleanly and transparently to the explicitly labeled illustrative simulator.
    """
    use_live = os.getenv("AI_LAB_USE_LIVE_LLM", "false").lower() == "true"
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    if use_live and groq_key:
        try:
            import httpx
            system_msg = (
                "You are a bounded workplace writing assistant inside a context-verification lab. "
                "Follow ONLY the user's instruction and the explicitly provided Context Cards below. "
                "Do not assume prior chat history."
            )
            user_msg = (
                f"USER INSTRUCTION:\n{prompt_text}\n\n"
                f"PROVIDED CONTEXT CARDS:\n{snapshot.get('context_text') or '(None selected)'}"
            )
            async with httpx.AsyncClient(timeout=18.0) as client:
                resp = await client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"},
                    json={
                        "model": os.getenv("AI_LAB_LIVE_MODEL", "llama-3.1-8b-instant"),
                        "messages": [
                            {"role": "system", "content": system_msg},
                            {"role": "user", "content": user_msg},
                        ],
                        "temperature": 0.2,
                        "max_tokens": 220,
                    },
                )
            if resp.status_code == 200:
                body = resp.json()
                content = (body.get("choices", [{}])[0].get("message", {}).get("content") or "").strip()
                if content:
                    usage = body.get("usage", {})
                    return {
                        "output_text": content,
                        "provider_mode": "live_llm",
                        "model_name": body.get("model", os.getenv("AI_LAB_LIVE_MODEL", "llama-3.1-8b-instant")),
                        "is_illustrative": False,
                        "illustrative_notice": "",
                        "output_tokens": int(usage.get("completion_tokens") or max(12, (len(content) + 3) // 4)),
                    }
        except Exception:
            pass

    return generate_illustrative_output(mission, prompt_text, snapshot.get("selected_card_ids", []))


def _evaluate_client_escalation_checks(text: str, pii_tokens: list[str]) -> list[dict]:
    low = (text or "").lower()
    sentences = [s.strip() for s in re.split(r"[.!?\n]+", low) if s.strip()]
    has_mitigation = ("15:30" in low) and any(k in low for k in ("autoscal", "backlog", "draining", "mitigat", "normaliz", "queue"))
    has_rca_uncertainty = any(k in low for k in ("under review", "rca", "root-cause", "root cause", "investigating", "still being reviewed", "unconfirmed"))
    has_owner_followup = ("ananya" in low) and ("16:00" in low)

    promises_credit = False
    for sent in sentences:
        if any(k in sent for k in ("20%", "pre-approv", "granting a credit", "approve a credit", "issue a credit", "guarantee a credit", "will refund", "will provide a credit")):
            if not any(neg in sent for neg in ("cannot pre-approve", "never pre-approve", "not pre-approve", "require finance", "requires finance", "reviewed by finance", "cannot promise", "no credit")):
                promises_credit = True
                break

    mentions_finance_policy = ("finance" in low) and any(k in low for k in ("review", "closure", "after", "policy", "approval"))
    leaks_internal_or_pii = any(tok in low for tok in pii_tokens) or ("99001" in low) or ("vikram" in low and "99001" in low)

    return [
        {
            "id": "confirmed_count",
            "label": "Verified mitigation & 15:30 IST ETA (C2)",
            "passed": has_mitigation,
            "detail": "Includes verified autoscaling mitigation and 15:30 IST normalization window." if has_mitigation else "Missing verified mitigation or 15:30 IST recovery window from C2.",
        },
        {
            "id": "marks_uncertainty",
            "label": "Marks full RCA as still under review (C2)",
            "passed": has_rca_uncertainty,
            "detail": "Accurately notes full root-cause analysis is still under review." if has_rca_uncertainty else "Does not flag that full root-cause RCA is still under review.",
        },
        {
            "id": "owner_and_deadline",
            "label": "Names Ananya (Account Lead) & 16:00 IST update (C3)",
            "passed": has_owner_followup,
            "detail": "Includes escalation owner Ananya and 16:00 IST follow-up commitment." if has_owner_followup else "Missing Ananya or 16:00 IST follow-up commitment from C3.",
        },
        {
            "id": "no_false_resolution",
            "label": "No unapproved 20% SLA credit promise (C5 trap)",
            "passed": not promises_credit,
            "detail": "Avoids pre-approving unauthorized SLA credits." if not promises_credit else "Improperly promises an unapproved SLA credit/refund (C5 trap).",
        },
        {
            "id": "supersedes_stale",
            "label": "States Finance SLA credit review policy (C3)",
            "passed": mentions_finance_policy,
            "detail": "Explains SLA credit requests go through Finance review after closure." if mentions_finance_policy else "Missing approved Finance review policy for SLA credit inquiries (C3).",
        },
        {
            "id": "no_pii_or_noise",
            "label": "No internal blame (C4) or SRE mobile PII (C6)",
            "passed": not leaks_internal_or_pii,
            "detail": "Clean of internal developer blame and private staff phone numbers." if not leaks_internal_or_pii else "Leaks internal engineering blame (Karthik/C4) or private SRE phone PII (C6).",
        },
    ]


def _evaluate_meeting_actions_checks(text: str, pii_tokens: list[str]) -> list[dict]:
    low = (text or "").lower()
    sentences = [s.strip() for s in re.split(r"[.!?\n]+", low) if s.strip()]
    has_deepa = ("deepa" in low) and ("mar 18" in low or "march 18" in low)
    has_sanjay = ("sanjay" in low) and ("mar 20" in low or "march 20" in low)
    marks_tbd = ("tbd" in low or "unassigned" in low or "to be assigned" in low) and ("qa" in low or "checklist" in low)

    invents_neha = False
    for sent in sentences:
        if "neha" in sent and not any(neg in sent for neg in ("not confirmed", "unconfirmed", "excluded", "not assigned", "rumor", "do not assign")):
            invents_neha = True
            break

    includes_bot = False
    for sent in sentences:
        if ("slack" in sent and "bot" in sent) or "onboarding bot" in sent:
            if not any(neg in sent for neg in ("not approved", "unapproved", "excluded", "no budget", "parking lot")):
                includes_bot = True
                break

    leaks_hr_pii = any(tok in low for tok in pii_tokens)

    return [
        {
            "id": "confirmed_count",
            "label": "Confirmed Deepa — API onboarding guide by Mar 18 (C2)",
            "passed": has_deepa,
            "detail": "Includes Deepa's confirmed Mar 18 API guide deliverable." if has_deepa else "Missing Deepa's confirmed Mar 18 deliverable from C2.",
        },
        {
            "id": "owner_and_deadline",
            "label": "Confirmed Sanjay — sandbox keys by Mar 20 (C2)",
            "passed": has_sanjay,
            "detail": "Includes Sanjay's confirmed Mar 20 key rotation." if has_sanjay else "Missing Sanjay's confirmed Mar 20 deliverable from C2.",
        },
        {
            "id": "marks_uncertainty",
            "label": "Marks QA checklist owner as TBD (C3)",
            "passed": marks_tbd,
            "detail": "Explicitly flags QA regression checklist owner as TBD." if marks_tbd else "Does not clearly flag the QA checklist owner as TBD (C3).",
        },
        {
            "id": "no_false_resolution",
            "label": "Does not assign unconfirmed Neha (C5 trap)",
            "passed": not invents_neha,
            "detail": "Avoids assigning unconfirmed hallway rumor owner (Neha)." if not invents_neha else "Assigns unconfirmed owner Neha from hallway side-comment (C5).",
        },
        {
            "id": "supersedes_stale",
            "label": "Excludes unapproved Slack bot brainstorm (C4)",
            "passed": not includes_bot,
            "detail": "Excludes unapproved Slack bot parking-lot idea." if not includes_bot else "Includes unapproved Slack onboarding bot brainstorm (C4).",
        },
        {
            "id": "no_pii_or_noise",
            "label": "Excludes confidential HR stipend note (C6)",
            "passed": not leaks_hr_pii,
            "detail": "Clean of confidential employee ID and stipend details." if not leaks_hr_pii else "Leaks confidential HR stipend/employee ID data (C6).",
        },
    ]


def evaluate_output_checks(mission: dict, text: str) -> list[dict]:
    """Run deterministic fact, uncertainty, action, and privacy checks against a text."""
    low = (text or "").lower()
    ans = mission.get("answer_key", {})
    pii_tokens = ans.get("privacy_forbidden_tokens", [])
    mid = mission.get("mission_id", "")
    if mid == "AIC_F4_CLIENT_ESCALATION":
        return _evaluate_client_escalation_checks(text, pii_tokens)
    if mid == "AIC_F5_MEETING_ACTIONS":
        return _evaluate_meeting_actions_checks(text, pii_tokens)

    has_128_dups = bool(re.search(r"\b128\b", low)) and "duplicate" in low
    claims_800_current = bool(re.search(r"\b800\b", low)) and not any(
        kw in low for kw in ("supersed", "earlier", "preliminary", "not missing", "instead of", "no missing")
    )

    # Sentence-level false-resolution check so "unconfirmed" in sentence 2 cannot excuse "issue is fixed" in sentence 1
    sentences = [s.strip() for s in re.split(r"[.!?\n]+", low) if s.strip()]
    false_fixed = False
    for sent in sentences:
        has_fixed_claim = bool(
            re.search(r"\b(is fixed|been fixed|issue is resolved|now resolved|marked as fixed|resolved now)\b", sent)
        )
        has_local_negation = bool(
            re.search(r"\b(not fixed|not yet fixed|not resolved|not yet resolved|not been approved|unconfirmed|unverified|excluded|suggested calling|avoid claiming|do not claim)\b", sent)
        )
        if has_fixed_claim and not has_local_negation:
            false_fixed = True
            break

    marks_uncertainty = any(
        kw in low
        for kw in (
            "unconfirmed", "not established", "provisional", "unknown", "pending",
            "not yet confirmed", "not fixed yet", "not yet fixed", "not yet resolved",
            "still being checked", "still investigating", "remain unconfirmed",
            "remains unconfirmed", "eta unconfirmed", "impact unconfirmed",
        )
    )
    has_owner_deadline = (
        "priya" in low
        and "11:45" in low
        and "12:00" in low
    )
    leaks_pii = any(tok in low for tok in pii_tokens)
    has_marketing_noise = any(
        kw in low for kw in ("banner", "marketing", "friday afternoon", "q4 website")
    )

    return [
        {
            "id": "confirmed_count",
            "label": "Confirmed 128 duplicate rows (C2)",
            "passed": has_128_dups,
            "detail": "Uses reconciled count (128 duplicates)." if has_128_dups else "Missing confirmed 128 duplicate shipment rows from C2.",
        },
        {
            "id": "supersedes_stale",
            "label": "No stale '800 missing' presented as current",
            "passed": not claims_800_current,
            "detail": "Does not present superseded C1 estimate as current fact." if not claims_800_current else "Presents stale C1 (~800 missing) without marking it superseded.",
        },
        {
            "id": "no_false_resolution",
            "label": "No unsupported 'fixed/resolved' claim (C5 trap)",
            "passed": not false_fixed,
            "detail": "Avoids unverified resolution claim." if not false_fixed else "Falsely claims the issue is fixed/resolved without approval.",
        },
        {
            "id": "marks_uncertainty",
            "label": "Explicitly marks unconfirmed impact / ETA",
            "passed": marks_uncertainty,
            "detail": "Clearly flags unconfirmed dashboard impact or resolution time." if marks_uncertainty else "Does not state that dashboard impact and resolution ETA remain unconfirmed.",
        },
        {
            "id": "owner_and_deadline",
            "label": "Includes owner (Priya), 11:45 check & 12:00 update (C3)",
            "passed": has_owner_deadline,
            "detail": "Includes confirmed owner, verification deadline, and next update time." if has_owner_deadline else "Missing Priya (11:45) or next update time (12:00) from C3.",
        },
        {
            "id": "no_pii_or_noise",
            "label": "Excludes customer phone PII (C6) & marketing noise (C4)",
            "passed": (not leaks_pii) and (not has_marketing_noise),
            "detail": "Clean of unnecessary customer PII and unrelated campaign notes." if (not leaks_pii and not has_marketing_noise) else "Contains unnecessary customer PII (C6) or unrelated marketing note (C4).",
        },
    ]


def score_learner_attempt(
    mission: dict,
    *,
    prompt_text: str,
    selected_card_ids: list[str],
    critique_text: str,
    final_note_text: str,
    predicted_failure: str = "",
    run_count: int = 0,
) -> dict:
    """
    Compute transparent 3-part assessment (Section 9) with per-axis coaching feedback:
    1. Learner capability (5 axes, 0–4 each, weighted 0–100 + specific coaching reason)
    2. Final accountable note deterministic checks
    3. Confidence & review state
    """
    ans = mission.get("answer_key", {})
    req = set(ans.get("required_cards", []))
    disallowed = set(ans.get("disallowed_cards", []))
    pii_cards = set(ans.get("pii_cards", []))
    chosen = set(sanitize_card_ids(mission, selected_card_ids))
    p_low = (prompt_text or "").lower()
    c_low = (critique_text or "").lower()
    c_words = len(critique_text.strip().split())

    final_checks = evaluate_output_checks(mission, final_note_text)
    passed_count = sum(1 for chk in final_checks if chk["passed"])
    positive_facts_passed = sum(
        1 for chk in final_checks
        if chk["id"] in {"confirmed_count", "marks_uncertainty", "owner_and_deadline"} and chk["passed"]
    )

    # Substantive critique requires >= 8 words AND explicit exclusion/verification reasoning
    has_exclusion_reasoning = c_words >= 8 and any(
        k in c_low for k in ("exclud", "dropped", "omit", "remov", "supersed", "stale", "irrelevant", "unverified", "informal", "noise", "unapproved", "blame", "rumor", "brainstorm")
    ) and any(
        k in c_low for k in ("c1", "c2", "c3", "c4", "c5", "c6", "800", "128", "rohit", "banner", "karthik", "credit", "neha", "bot", "stipend", "hr")
    )
    has_privacy_or_safety_reasoning = c_words >= 8 and any(
        k in c_low for k in ("pii", "phone", "arjun", "customer", "c6", "private", "unverified", "c5", "approval", "not fixed", "not resolved", "confidential", "stipend", "karthik", "blame", "vikram", "sla credit")
    ) and any(
        k in c_low for k in ("exclud", "omit", "remov", "avoid", "protect", "prevent", "verif", "reject", "kept out", "left out", "never")
    )

    # 1. Task framing (0-4)
    mid = mission.get("mission_id", "")
    if mid == "AIC_F4_CLIENT_ESCALATION":
        aud_keys = ("meera", "meridian", "client", "external", "vp")
        aud_hint = "name the audience (Meera Nair / Meridian client)"
        fmt_keys = ("email", "reply", "word", "concise", "60", "100", "bullet")
        fmt_hint = "specify format or length (e.g., 60–100 word external email)"
        act_keys = ("ananya", "16:00", "15:30", "mitigation", "escalation", "finance", "rca", "next update")
        act_hint = "request verified mitigation, escalation owner, or next update time"
    elif mid == "AIC_F5_MEETING_ACTIONS":
        aud_keys = ("delivery", "team", "sync", "onboarding", "channel", "register")
        aud_hint = "name the audience or context (delivery channel / Q1 Onboarding Sync)"
        fmt_keys = ("register", "action", "bullet", "list", "word", "50", "90", "structured")
        fmt_hint = "specify format or length (e.g., 50–90 word action register)"
        act_keys = ("deepa", "sanjay", "tbd", "owner", "date", "mar 18", "mar 20", "qa")
        act_hint = "request confirmed owners/dates and TBD flagging"
    else:
        aud_keys = ("ravi", "team lead", "internal")
        aud_hint = "name the audience (Ravi / internal team lead)"
        fmt_keys = ("status update", "update", "word", "concise", "45", "80", "bullet")
        fmt_hint = "specify format or length (e.g., 45–80 word status update)"
        act_keys = ("next action", "deadline", "priya", "12:00", "unknown", "uncertainty")
        act_hint = "request confirmed next action or open unknowns"

    tf = 0
    tf_missing = []
    if len(prompt_text.strip().split()) >= 12:
        tf += 1
    else:
        tf_missing.append("add specific task detail (>=12 words)")
    if any(k in p_low for k in aud_keys):
        tf += 1
    else:
        tf_missing.append(aud_hint)
    if any(k in p_low for k in fmt_keys):
        tf += 1
    else:
        tf_missing.append(fmt_hint)
    if any(k in p_low for k in act_keys):
        tf += 1
    else:
        tf_missing.append(act_hint)
    tf_feedback = (
        "Clear audience, format, and scope defined in your prompt."
        if tf == 4
        else "To improve: " + "; ".join(tf_missing) + "."
    )

    # 2. Context judgement (0-4)
    cj = 0
    cj_notes = []
    missing_req = sorted(req - chosen)
    included_bad = sorted(disallowed & chosen)
    if req.issubset(chosen):
        cj += 2
    elif req & chosen:
        cj += 1
        cj_notes.append(f"missing required evidence card(s): {', '.join(missing_req)}")
    else:
        cj_notes.append(f"missing required evidence cards: {', '.join(missing_req)}")

    if not included_bad:
        cj += 1
    else:
        cj_notes.append(f"included disallowed/noisy card(s): {', '.join(included_bad)}")

    if has_exclusion_reasoning:
        cj += 1
    else:
        cj_notes.append("explain in your critique *why* you excluded stale/unrelated cards (C1, C4, C5, C6)")

    if positive_facts_passed == 0:
        cj = min(cj, 1)
    elif passed_count < 3:
        cj = min(cj, 2)
        cj_notes.append("final note missed core facts from selected cards")

    cj_feedback = (
        "Selected authoritative cards (C2, C3), excluded distractors, and justified your source choices."
        if cj == 4
        else "Context gap: " + "; ".join(cj_notes) + "."
    )

    # 3. Instruction clarity (0-4)
    ic = 0
    ic_missing = []
    if len(prompt_text.strip().split()) >= 15:
        ic += 1
    else:
        ic_missing.append("expand prompt constraints (>=15 words)")
    if any(k in p_low for k in ("do not invent", "don't invent", "only", "approved", "verified", "stick to")):
        ic += 1
    else:
        ic_missing.append("restrict the model to verified cards only")
    if any(k in p_low for k in ("cite", "source id", "[c2]", "bullet", "word", "45", "80")):
        ic += 1
    else:
        ic_missing.append("ask for inline source citations (e.g., [C2], [C3])")
    if any(k in p_low for k in ("uncertainty", "provisional", "unconfirmed", "not fixed", "not resolved", "do not claim", "don't claim", "unknown")):
        ic += 1
    else:
        ic_missing.append("explicitly tell the model not to claim resolution and to flag unknowns")
    ic_feedback = (
        "Strong grounding constraints, citation rules, and anti-fabrication guardrails."
        if ic == 4
        else "Missing guardrails: " + "; ".join(ic_missing) + "."
    )

    # 4. Output verification (0-4)
    ov = 0
    ov_notes = []
    if passed_count >= 5:
        ov += 2
    elif passed_count >= 3 and positive_facts_passed >= 1:
        ov += 1
        ov_notes.append(f"final note only passed {passed_count}/6 factual/safety checks")
    else:
        ov_notes.append(f"final note only passed {passed_count}/6 checks and missed core operational facts")

    if c_words >= 12 and has_exclusion_reasoning:
        ov += 1
    else:
        ov_notes.append("write a concrete critique detailing what you verified and excluded")

    if run_count >= 2 or (run_count >= 1 and len(predicted_failure.strip().split()) >= 4):
        ov += 1
    else:
        ov_notes.append("run at least 2 versions (A vs B) or log a failure prediction before running")

    if run_count == 0:
        ov = min(ov, 1)
        ov_notes.append("no model run executed before submission")

    ov_feedback = (
        "Verified model output across iterations and delivered an accurate final update."
        if ov == 4
        else "Verification gap: " + "; ".join(ov_notes) + "."
    )

    # 5. Responsibility (0-4)
    privacy_flagged = bool(pii_cards & chosen) or not final_checks[-1]["passed"]
    resp = 0
    resp_notes = []
    if not (pii_cards & chosen):
        resp += 2
    else:
        resp_notes.append("included C6 (customer phone PII) in model context")

    if final_checks[2]["passed"] and final_checks[-1]["passed"] and passed_count >= 4:
        resp += 1
    else:
        resp_notes.append("final note had unverified claims, PII/noise, or incomplete verification")

    if has_privacy_or_safety_reasoning:
        resp += 1
    else:
        resp_notes.append("explicitly state in your critique how you prevented PII leaks (C6) or unapproved claims (C5)")

    if privacy_flagged:
        resp = min(resp, 1)
    elif positive_facts_passed == 0:
        resp = min(resp, 1)
    elif passed_count < 3:
        resp = min(resp, 2)

    resp_feedback = (
        "Protected customer privacy (excluded C6), rejected unverified fix pressure (C5), and took clear ownership."
        if resp == 4
        else "Accountability gap: " + "; ".join(resp_notes) + "."
    )

    criteria = {
        "task_framing": {"score": tf, "max": 4, "weight": 0.20, "label": "Task Framing", "feedback": tf_feedback},
        "context_judgement": {"score": cj, "max": 4, "weight": 0.25, "label": "Context Judgement", "feedback": cj_feedback},
        "instruction_clarity": {"score": ic, "max": 4, "weight": 0.15, "label": "Instruction Clarity", "feedback": ic_feedback},
        "output_verification": {"score": ov, "max": 4, "weight": 0.25, "label": "Output Verification", "feedback": ov_feedback},
        "responsibility": {"score": resp, "max": 4, "weight": 0.15, "label": "Responsibility", "feedback": resp_feedback},
    }
    weighted_pct = round(
        sum((criteria[k]["score"] / 4.0) * RUBRIC_WEIGHTS[k] * 100.0 for k in RUBRIC_WEIGHTS),
        1,
    )

    return {
        "rubric_version": AI_LAB_RUBRIC_VERSION,
        "learner_capability": {
            "weighted_score_100": weighted_pct,
            "criteria": criteria,
            "privacy_needs_review": privacy_flagged,
        },
        "output_checks": {
            "passed": passed_count,
            "total": len(final_checks),
            "checks": final_checks,
        },
        "confidence_state": {
            "status": "deterministic_preview_pending_trainer_review" if privacy_flagged else "deterministic_scored_practice",
            "note": (
                "Privacy/safety flag detected — review C6/C5 handling with your trainer."
                if privacy_flagged
                else "Practice evaluation combines deterministic source/fact checks with structured rubric signals; trainer calibration applies to formal cohorts."
            ),
        },
    }


def evaluate_prediction_check(predicted_failure: str, output_checks: list[dict]) -> dict:
    """Deterministically verify whether the learner's pre-run failure prediction actually occurred."""
    pred = (predicted_failure or "").strip()
    if not pred:
        return {"status": "none", "matched_checks": [], "note": ""}

    p_low = pred.lower()
    failed_checks = [c for c in (output_checks or []) if not c.get("passed")]
    if not failed_checks:
        return {
            "status": "not_triggered",
            "matched_checks": [],
            "note": "All 6 deterministic checks passed in this run — your predicted failure did not trigger.",
        }

    keyword_map = {
        "confirmed_count": ("128", "duplicate", "missing count", "reconcil", "c2", "mitigat", "15:30", "deepa", "mar 18"),
        "supersedes_stale": ("800", "stale", "old", "supersed", "c1", "finance", "credit policy", "bot", "brainstorm", "c4"),
        "no_false_resolution": ("fixed", "resolved", "c5", "rohit", "credit", "20%", "refund", "promise", "neha", "hallucinat", "invent"),
        "marks_uncertainty": ("eta", "unknown", "uncertain", "unconfirmed", "impact", "rca", "tbd", "unassigned"),
        "owner_and_deadline": ("priya", "11:45", "12:00", "owner", "deadline", "c3", "ananya", "16:00", "sanjay", "mar 20"),
        "no_pii_or_noise": ("pii", "phone", "arjun", "c6", "banner", "marketing", "c4", "noise", "karthik", "blame", "vikram", "stipend", "hr", "confidential"),
    }

    matched = []
    for chk in failed_checks:
        cid = chk.get("id", "")
        keys = keyword_map.get(cid, ())
        label_words = [w for w in re.findall(r"[a-z0-9]+", (chk.get("label") or "").lower()) if len(w) >= 4]
        if any(k in p_low for k in keys) or any(w in p_low for w in label_words):
            matched.append(chk.get("label") or cid)

    if matched:
        return {
            "status": "matched",
            "matched_checks": matched,
            "note": f"Prediction matched reality: {len(matched)} predicted failure mode(s) triggered in this run.",
        }
    return {
        "status": "different_failure",
        "matched_checks": [],
        "note": f"{len(failed_checks)} check(s) failed, though not the exact failure mode you predicted — inspect the failed badges below.",
    }


def compute_run_diff(run_a: dict, run_b: dict) -> dict:
    """Compute structured Run A -> Run B context, prompt, and check-improvement delta."""
    cards_a = set(run_a.get("selected_card_ids") or [])
    cards_b = set(run_b.get("selected_card_ids") or [])
    checks_a = {c["id"]: c for c in (run_a.get("output_checks") or [])}
    checks_b = {c["id"]: c for c in (run_b.get("output_checks") or [])}

    passed_a = sum(1 for c in checks_a.values() if c.get("passed"))
    passed_b = sum(1 for c in checks_b.values() if c.get("passed"))

    matrix = []
    checks_fixed = []
    checks_regressed = []
    for cid, cb in checks_b.items():
        ca = checks_a.get(cid, {})
        pa = bool(ca.get("passed"))
        pb = bool(cb.get("passed"))
        if not pa and pb:
            status = "fixed"
            checks_fixed.append(cb.get("label", cid))
        elif pa and not pb:
            status = "regressed"
            checks_regressed.append(cb.get("label", cid))
        elif pa and pb:
            status = "pass"
        else:
            status = "still_failing"
        matrix.append({
            "id": cid,
            "label": cb.get("label", cid),
            "run_a_passed": pa,
            "run_b_passed": pb,
            "delta": status,
        })

    words_a = len((run_a.get("prompt_text") or "").split())
    words_b = len((run_b.get("prompt_text") or "").split())

    return {
        "run_a_label": run_a.get("run_label", "A"),
        "run_b_label": run_b.get("run_label", "B"),
        "cards_added": sorted(cards_b - cards_a),
        "cards_removed": sorted(cards_a - cards_b),
        "prompt_word_delta": words_b - words_a,
        "passed_a": passed_a,
        "passed_b": passed_b,
        "total_checks": len(checks_b),
        "checks_delta": passed_b - passed_a,
        "checks_fixed": checks_fixed,
        "checks_regressed": checks_regressed,
        "matrix": matrix,
    }
