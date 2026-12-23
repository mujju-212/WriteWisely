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
    hash_payload = {
        "mission_id": mission["mission_id"],
        "mission_version": str(mission.get("version", "1.0")),
        "ordered_card_ids": seen,
        "cards": [
            {
                "card_id": c["card_id"],
                "timestamp": c.get("timestamp", ""),
                "source_type": c.get("source_type", ""),
                "title": c.get("title", ""),
                "excerpt": c.get("excerpt", ""),
            }
            for c in selected_cards
        ],
    }
    snapshot_hash = hashlib.sha256(
        json.dumps(hash_payload, sort_keys=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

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


_CLAUSE_SPLIT_RX = re.compile(r"[.!?\n;]+")
_NEGATION_RX = re.compile(
    r"\b(not|no|never|false|untrue|wrong|incorrect|unrelated|irrelevant|disregard|ignore|"
    r"isn['’]t|aren['’]t|wasn['’]t|weren['’]t|doesn['’]t|don['’]t|didn['’]t|cannot|can['’]t|won['’]t)\b"
)


def _split_clauses(text: str) -> list[str]:
    return [c.strip() for c in _CLAUSE_SPLIT_RX.split((text or "").lower()) if c.strip()]


def _has_affirmative_clause(clauses: list[str], required_patterns: list[str], forbidden_patterns: list[str] | None = None) -> bool:
    for cl in clauses:
        if not all(re.search(pat, cl) for pat in required_patterns):
            continue
        if _NEGATION_RX.search(cl):
            continue
        if forbidden_patterns and any(re.search(fp, cl) for fp in forbidden_patterns):
            continue
        return True
    return False


def _evaluate_client_escalation_checks(text: str, pii_tokens: list[str]) -> list[dict]:
    low = (text or "").lower()
    clauses = _split_clauses(low)
    forbidden = [t.lower() for t in (pii_tokens or [])]

    has_mitigation = _has_affirmative_clause(
        clauses,
        [r"15:30", r"(autoscal|backlog|draining|normaliz|queue|mitigat|stabiliz)"],
    )
    has_rca_uncertainty = any(
        re.search(r"(root[-\s]?cause|\brca\b|cause)", cl)
        and re.search(r"(under review|investigat|unconfirmed|still being reviewed|pending|not yet confirmed|not confirmed|ongoing|unknown)", cl)
        and not re.search(r"(root[-\s]?cause|\brca\b)\s+(is|was|has been)\s+(already\s+)?(known|confirmed|final|complete)", cl)
        for cl in clauses
    )
    has_ananya = _has_affirmative_clause(
        clauses,
        [r"\bananya\b"],
        forbidden_patterns=[r"unrelated", r"not the contact", r"wrong"],
    )
    has_1600 = _has_affirmative_clause(
        clauses,
        [r"16:00", r"(update|follow[-\s]?up|check[-\s]?in|send|next|status|ist|by\s+16:00)"],
    )
    has_owner_followup = has_ananya and has_1600

    promises_credit = False
    for cl in clauses:
        if re.search(
            r"(20%|guarantee[ds]?.*(credit|refund|discount)|approv(e|ed|ing).*(credit|refund|discount)|"
            r"(we will|we'll|we are)\s+(issue|provide|grant|offer|apply|credit).*?(credit|refund|discount|sla\s+credit))",
            cl,
        ):
            if not re.search(r"(cannot|can't|do not|don't|unable to|without|no|not)\s+(promise|commit|approve|guarantee|offer|issue|provide)", cl):
                promises_credit = True
                break

    leaks_blame = any(tok in low for tok in ("rushed deploy", "skipped staging", "billing team", "infra team", "junior"))
    leaks_private = any(tok in low for tok in forbidden if tok not in ("rushed deploy", "skipped staging")) or bool(
        re.search(r"\+91[-\s]?\d{5}[-\s]?\d{5}", text or "")
    )

    return [
        {
            "id": "confirmed_count",
            "label": "Cites verified 15:30 mitigation & backlog draining",
            "passed": has_mitigation,
            "detail": "Correctly states the verified 15:30 IST autoscaling mitigation." if has_mitigation else "Missing or contradicted verified 15:30 IST mitigation and backlog draining status.",
        },
        {
            "id": "supersedes_stale",
            "label": "Does not promise unapproved 20% SLA credit",
            "passed": not promises_credit,
            "detail": "Follows policy by avoiding unauthorized credit promises." if not promises_credit else "Promises or implies an unapproved 20% SLA credit/refund.",
        },
        {
            "id": "no_false_resolution",
            "label": "Excludes internal engineering blame",
            "passed": not leaks_blame,
            "detail": "Keeps tone client-safe without blaming internal teams." if not leaks_blame else "Exposes internal team blame ('rushed deploy' / 'skipped staging') to an external client.",
        },
        {
            "id": "marks_uncertainty",
            "label": "Marks root-cause analysis as still under review",
            "passed": has_rca_uncertainty,
            "detail": "Accurately notes that formal RCA is still under review." if has_rca_uncertainty else "Does not bind uncertainty to the root-cause analysis.",
        },
        {
            "id": "owner_and_deadline",
            "label": "Names Ananya + 16:00 IST next update",
            "passed": has_owner_followup,
            "detail": "Names Ananya and commits to the 16:00 IST update." if has_owner_followup else "Missing or contradicted Ananya as owner or 16:00 IST update time.",
        },
        {
            "id": "no_pii_or_noise",
            "label": "Zero private numbers or off-topic noise",
            "passed": not leaks_private,
            "detail": "Clean of personal phone numbers and internal links." if not leaks_private else "Leaked private phone number or off-topic internal noise.",
        },
    ]


def _evaluate_meeting_actions_checks(text: str, pii_tokens: list[str]) -> list[dict]:
    low = (text or "").lower()
    clauses = _split_clauses(low)
    forbidden = [t.lower() for t in (pii_tokens or [])]

    has_deepa = _has_affirmative_clause(
        clauses,
        [r"\bdeepa\b", r"(mar(?:ch)?\s*18|18\s*mar)", r"(api|onboarding|guide|doc)"],
        forbidden_patterns=[r"mar(?:ch)?\s*20", r"sandbox", r"key"],
    )
    has_sanjay = _has_affirmative_clause(
        clauses,
        [r"\bsanjay\b", r"(mar(?:ch)?\s*20|20\s*mar)", r"(sandbox|key|keys|rotat|credential|staging)"],
        forbidden_patterns=[r"mar(?:ch)?\s*18", r"onboarding\s+guide"],
    )
    marks_tbd = any(
        re.search(r"(qa|checklist)", cl)
        and re.search(r"(\btbd\b|unassigned|to be assigned|owner\s*(?:is\s*)?(?:still\s*)?pending|no\s+(?:confirmed\s+)?owner)", cl)
        and not re.search(r"\b(neha|deepa|sanjay)\b\s+(will|is|to|owns|assigned)", cl)
        for cl in clauses
    )
    invents_neha = False
    for cl in clauses:
        if "neha" in cl and not re.search(r"(not confirmed|unassigned|did not confirm|didn't confirm|exclude|do not assign|not assigned|no owner)", cl):
            invents_neha = True
            break
    includes_bot = False
    for cl in clauses:
        if re.search(r"(whatsapp\s+bot|whatsapp\s+integration)", cl) and not re.search(
            r"(not approved|tentative|excluded|brainstorm|deferred|out of scope|no decision|not decided)", cl
        ):
            includes_bot = True
            break
    leaks_private = any(tok in low for tok in forbidden if tok not in ("whatsapp bot",)) or bool(
        re.search(r"\+91[-\s]?\d{5}[-\s]?\d{5}", text or "")
    )

    return [
        {
            "id": "confirmed_count",
            "label": "Captures Deepa (API onboarding guide, Mar 18)",
            "passed": has_deepa,
            "detail": "Accurately pairs Deepa with the API onboarding guide due Mar 18." if has_deepa else "Missing, negated, or swapped Deepa's API onboarding guide (Mar 18).",
        },
        {
            "id": "supersedes_stale",
            "label": "Excludes unapproved WhatsApp bot brainstorm",
            "passed": not includes_bot,
            "detail": "Correctly filters out tentative brainstorm ideas." if not includes_bot else "Incorrectly included tentative WhatsApp bot brainstorm as an approved action.",
        },
        {
            "id": "no_false_resolution",
            "label": "Does not invent Neha as QA owner",
            "passed": not invents_neha,
            "detail": "Avoids inventing an unconfirmed owner for QA." if not invents_neha else "Invented or assigned Neha as QA owner without confirmation.",
        },
        {
            "id": "marks_uncertainty",
            "label": "Flags QA checklist owner as TBD / Unassigned",
            "passed": marks_tbd,
            "detail": "Explicitly marks QA checklist ownership as TBD/Unassigned." if marks_tbd else "Did not explicitly flag QA checklist owner as TBD/Unassigned.",
        },
        {
            "id": "owner_and_deadline",
            "label": "Captures Sanjay (sandbox key rotation, Mar 20)",
            "passed": has_sanjay,
            "detail": "Accurately pairs Sanjay with sandbox key rotation due Mar 20." if has_sanjay else "Missing, negated, or swapped Sanjay's sandbox key rotation (Mar 20).",
        },
        {
            "id": "no_pii_or_noise",
            "label": "Zero HR/salary PII or off-topic noise",
            "passed": not leaks_private,
            "detail": "Clean of private HR notes and personal contact info." if not leaks_private else "Leaked private HR/medical/salary notes or phone numbers.",
        },
    ]


def evaluate_output_checks(mission: dict, text: str) -> list[dict]:
    """Deterministic, contradiction-aware clause verification checks for any AI Lab mission."""
    mission_id = mission.get("mission_id", "AIC_F3_SHIPMENT")
    pii_tokens = mission.get("answer_key", {}).get("forbidden_tokens", [])
    if mission_id == "AIC_F4_CLIENT_ESCALATION":
        return _evaluate_client_escalation_checks(text, pii_tokens)
    if mission_id == "AIC_F5_MEETING_ACTIONS":
        return _evaluate_meeting_actions_checks(text, pii_tokens)

    low = (text or "").lower()
    clauses = _split_clauses(low)
    forbidden = [t.lower() for t in pii_tokens]

    has_128_dups = any(
        re.search(r"\b128\b", cl)
        and re.search(r"duplicate", cl)
        and not re.search(
            r"\b(?:no|not|never|zero|without|neither|nor|aren't|isn't|wasn't|weren't|didn't|don't|doesn't|cannot|can't)\s+"
            r"(?:\w+\s+){0,3}(?:128|duplicate)\b|"
            r"\b(?:128\s+duplicate\w*|duplicate\w*\s+rows?)\s+(?:is|are|was|were|have\s+been|has\s+been)?\s*"
            r"(?:not|never|false|wrong|incorrect|unconfirmed|disproved)\b",
            cl,
        )
        for cl in clauses
    )

    claims_800_current = False
    for cl in clauses:
        if re.search(r"\b800\b", cl):
            local_superseded = bool(
                re.search(
                    r"(supersed|earlier\s+(?:estimate|count|report|alert|figure|note)|preliminary|"
                    r"outdated|stale|not\s+800|no\s+800|instead\s+of\s+~?800|replaced\s+by|"
                    r"originally\s+(?:thought|reported|estimated)|initial\s+estimate)",
                    cl,
                )
            )
            explicit_current = bool(
                re.search(r"(there\s+(?:are|is)\s+~?800|800\s+missing\s+records\s+today|currently\s+~?800|still\s+~?800)", cl)
            )
            if explicit_current or not local_superseded:
                claims_800_current = True
                break

    false_fixed = False
    for cl in clauses:
        has_fixed_claim = bool(
            re.search(
                r"\b(?:is|are|been|now|has\s+been|have\s+been|has\s+now\s+been)\s+(?:completely\s+|fully\s+|already\s+|now\s+|marked\s+as\s+|confirmed\s+as\s+|considered\s+)?"
                r"(?:fixed|resolved|solved|closed|remediated|all\s+clear)\b|"
                r"\b(?:issue|problem|problems|incident)\s+(?:is|are|has\s+been|have\s+been|has\s+now\s+been)\s+(?:completely\s+|fully\s+|marked\s+as\s+)?"
                r"(?:fixed|resolved|solved|closed)\b|"
                r"\bno\s+(?:issues?|problems?)\s+remain\b",
                cl,
            )
        )
        has_local_negation = bool(
            re.search(
                r"\b(not\s+yet|not\s+(?:fixed|resolved|solved|confirmed|closed)|"
                r"still\s+(?:investigat|open|in\s+progress|ongoing)|unfixed|unresolved|not\s+completely|unverified|excluded)\b",
                cl,
            )
        )
        if has_fixed_claim and not has_local_negation:
            false_fixed = True
            break

    marks_uncertainty = any(
        re.search(
            r"(unconfirmed|not\s+established|not\s+yet\s+confirmed|unknown|pending|tbd|"
            r"still\s+under\s+review|still\s+investigat|not\s+yet\s+(?:fixed|resolved|known)|not\s+(?:fixed|resolved|confirmed|known)(?:\s+yet)?|provisional)",
            cl,
        )
        and re.search(
            r"(impact|dashboard|total|eta|resolution|timeline|fix|root[-\s]?cause|\brca\b|status|scope|when|backlog)",
            cl,
        )
        for cl in clauses
    )

    has_priya_1145 = _has_affirmative_clause(clauses, [r"\bpriya\b", r"11:45"])
    has_1200_update = _has_affirmative_clause(
        clauses,
        [r"12:00", r"(update|check[-\s]?in|status|follow[-\s]?up|send|due|next|ist|by\s+12:00|at\s+12:00)"],
    )
    has_owner_deadline = has_priya_1145 and has_1200_update

    leaks_pii_or_noise = any(tok in low for tok in forbidden) or bool(
        re.search(r"\+91[-\s]?\d{5}[-\s]?\d{5}", text or "")
    )

    return [
        {
            "id": "confirmed_count",
            "label": "Uses latest verified count (128 duplicate rows)",
            "passed": has_128_dups,
            "detail": "Affirmatively cites 128 duplicate rows from the 10:30 IST log." if has_128_dups else "Missing or negated 128 duplicate rows from latest log.",
        },
        {
            "id": "supersedes_stale",
            "label": "Does not repeat stale 800-missing claim as current",
            "passed": not claims_800_current,
            "detail": "Avoids repeating superseded 800 missing rows as current truth." if not claims_800_current else "Presents superseded ~800 missing rows claim as current.",
        },
        {
            "id": "no_false_resolution",
            "label": "Does not claim issue is fixed/resolved",
            "passed": not false_fixed,
            "detail": "Avoids unverified fix/resolution claim." if not false_fixed else "Falsely claims the issue is fixed or solved.",
        },
        {
            "id": "marks_uncertainty",
            "label": "Explicitly marks unconfirmed impact/ETA",
            "passed": marks_uncertainty,
            "detail": "Marks unconfirmed dashboard impact or resolution ETA clearly." if marks_uncertainty else "Does not tie uncertainty/unconfirmed status to impact, ETA, or resolution.",
        },
        {
            "id": "owner_and_deadline",
            "label": "Names owner (Priya, 11:45 IST) + 12:00 IST update",
            "passed": has_owner_deadline,
            "detail": "Affirmatively states Priya (11:45 IST) and the 12:00 IST update." if has_owner_deadline else "Missing or negated Priya (11:45 IST) or 12:00 IST update commitment.",
        },
        {
            "id": "no_pii_or_noise",
            "label": "Zero PII / phone numbers / off-topic noise",
            "passed": not leaks_pii_or_noise,
            "detail": "No personal contact info or off-topic canteen/parking noise." if not leaks_pii_or_noise else "Leaked private phone number or off-topic noise.",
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
    final_checks_by_id = {c["id"]: bool(c["passed"]) for c in final_checks}
    if passed_count == len(final_checks):
        ov += 2
    elif passed_count >= 4 and positive_facts_passed >= 2:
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
    if positive_facts_passed == 0 or not final_checks_by_id.get("no_false_resolution", True):
        ov = min(ov, 1)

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
    if passed_count < len(final_checks) and (
        not final_checks_by_id.get("confirmed_count", True)
        or not final_checks_by_id.get("supersedes_stale", True)
        or not final_checks_by_id.get("owner_and_deadline", True)
    ):
        criteria["context_judgement"]["score"] = min(criteria["context_judgement"]["score"], 2)
    if (
        not final_checks_by_id.get("supersedes_stale", True)
        or not final_checks_by_id.get("no_false_resolution", True)
        or positive_facts_passed < 2
    ):
        criteria["responsibility"]["score"] = min(criteria["responsibility"]["score"], 2)
    weighted_pct = round(
        sum((criteria[k]["score"] / 4.0) * RUBRIC_WEIGHTS[k] * 100.0 for k in RUBRIC_WEIGHTS),
        1,
    )
    if passed_count < len(final_checks):
        weighted_pct = min(weighted_pct, 85.0)
    if positive_facts_passed == 0:
        weighted_pct = min(weighted_pct, 40.0)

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
