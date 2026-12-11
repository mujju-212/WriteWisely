"""
services/llm_service.py — Production-Hardened LLM Service

Improvements:
- Persistent pooled httpx.AsyncClient (no per-request TLS handshake overhead)
- Concurrency semaphore to protect upstream quotas under multi-user load
- Strict provider allowlist (ALLOWED_LLM_PROVIDERS) — no silent fallback to unapproved providers
- Gemini API key sent via x-goog-api-key header (never in URL query string)
- Structured JSON mode via Gemini responseMimeType: application/json
- Exponential backoff retries on 429 / 5xx / timeout only (never on 4xx auth/validation)
- Token & latency telemetry without logging raw student draft text
- Explicit structured failure payloads (never fabricates fake scores)
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import random
import re
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx

from config import (
    ALLOWED_LLM_PROVIDERS,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    HF_API_KEY,
    HF_MODEL,
    LLM_MAX_CONCURRENCY,
    LLM_MODEL,
    OPENROUTER_API_KEY,
)

logger = logging.getLogger("writewisely.llm")

_CONNECT_TIMEOUT = 5.0
_READ_TIMEOUT = 25.0
_DEFAULT_MAX_TOKENS = 900
_DEFAULT_TEMPERATURE = 0.2
_MAX_RETRIES = 2
_JSON_HINT = "Return ONLY valid JSON. Do not use markdown or code fences."

_http_client: Optional[httpx.AsyncClient] = None
_llm_semaphore: Optional[asyncio.Semaphore] = None


def _get_http_client() -> httpx.AsyncClient:
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=_CONNECT_TIMEOUT, read=_READ_TIMEOUT, write=10.0, pool=5.0),
            limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
        )
    return _http_client


def _get_semaphore() -> asyncio.Semaphore:
    global _llm_semaphore
    if _llm_semaphore is None:
        _llm_semaphore = asyncio.Semaphore(max(1, LLM_MAX_CONCURRENCY))
    return _llm_semaphore


async def close_llm_client() -> None:
    """Close shared HTTP client cleanly on FastAPI shutdown."""
    global _http_client
    if _http_client is not None and not _http_client.is_closed:
        await _http_client.aclose()
        _http_client = None


def _provider_is_allowed(provider: str) -> bool:
    normalized = "hf" if provider == "huggingface" else provider
    return normalized in ALLOWED_LLM_PROVIDERS or provider in ALLOWED_LLM_PROVIDERS


def _pick_provider() -> Optional[str]:
    forced = os.getenv("LLM_PROVIDER", "").strip().lower()
    if forced in {"gemini", "openrouter", "huggingface", "hf"}:
        canonical = "huggingface" if forced in {"huggingface", "hf"} else forced
        if not _provider_is_allowed(canonical):
            logger.warning("Forced LLM_PROVIDER '%s' is not in ALLOWED_LLM_PROVIDERS.", forced)
            return None
        if canonical == "gemini" and GEMINI_API_KEY:
            return "gemini"
        if canonical == "openrouter" and OPENROUTER_API_KEY:
            return "openrouter"
        if canonical == "huggingface" and HF_API_KEY:
            return "huggingface"
        return None

    if GEMINI_API_KEY and _provider_is_allowed("gemini"):
        return "gemini"
    if OPENROUTER_API_KEY and _provider_is_allowed("openrouter"):
        return "openrouter"
    if HF_API_KEY and _provider_is_allowed("huggingface"):
        return "huggingface"
    return None


def _model_for_provider(provider: str) -> str:
    if provider == "gemini":
        return GEMINI_MODEL
    if provider == "openrouter":
        return LLM_MODEL
    return HF_MODEL


def _strip_code_fences(text: str) -> str:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\n?", "", cleaned)
        cleaned = re.sub(r"\n?```$", "", cleaned)
    return cleaned.strip()


def _extract_json(text: str) -> Optional[dict]:
    if not text:
        return None
    cleaned = _strip_code_fences(text)
    match = re.search(r"\{.*\}", cleaned, re.S)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def _messages_to_prompt(messages: List[Dict[str, str]]) -> str:
    parts = []
    for msg in messages:
        role = (msg.get("role") or "user").upper()
        content = msg.get("content") or ""
        parts.append(f"{role}: {content}")
    return "\n".join(parts).strip()


async def _post_with_retries(url: str, *, headers: dict, json_body: dict) -> httpx.Response:
    client = _get_http_client()
    last_exc: Optional[Exception] = None
    for attempt in range(_MAX_RETRIES + 1):
        try:
            async with _get_semaphore():
                resp = await client.post(url, headers=headers, json=json_body)
            if resp.status_code in {429, 500, 502, 503, 504} and attempt < _MAX_RETRIES:
                retry_after = resp.headers.get("Retry-After")
                delay = float(retry_after) if (retry_after and retry_after.isdigit()) else (0.6 * (2 ** attempt) + random.uniform(0.05, 0.25))
                await asyncio.sleep(min(delay, 6.0))
                continue
            resp.raise_for_status()
            return resp
        except (httpx.TimeoutException, httpx.ConnectError, httpx.RemoteProtocolError) as exc:
            last_exc = exc
            if attempt < _MAX_RETRIES:
                await asyncio.sleep(0.5 * (2 ** attempt) + random.uniform(0.05, 0.2))
                continue
            raise
    if last_exc:
        raise last_exc
    raise RuntimeError("Upstream LLM request failed")


async def _call_gemini_with_meta(
    system_prompt: str,
    user_message: str,
    max_tokens: int,
    temperature: float,
    json_mode: bool = False,
) -> Tuple[str, Dict[str, Any]]:
    if not GEMINI_API_KEY:
        raise RuntimeError("Missing Gemini API key")

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": GEMINI_API_KEY,
    }
    gen_config: Dict[str, Any] = {
        "maxOutputTokens": max_tokens,
        "temperature": temperature,
    }
    if json_mode:
        gen_config["responseMimeType"] = "application/json"

    body: Dict[str, Any] = {
        "contents": [{"role": "user", "parts": [{"text": user_message}]}],
        "generationConfig": gen_config,
    }
    if system_prompt:
        body["systemInstruction"] = {"parts": [{"text": system_prompt}]}

    started = time.monotonic()
    resp = await _post_with_retries(url, headers=headers, json_body=body)
    latency_ms = round((time.monotonic() - started) * 1000, 1)
    data = resp.json()

    candidates = data.get("candidates", [])
    if not candidates:
        raise RuntimeError("No candidates returned from Gemini")
    parts = candidates[0].get("content", {}).get("parts", [])
    text = "".join(part.get("text", "") for part in parts).strip()
    usage = data.get("usageMetadata", {})
    meta = {
        "provider": "gemini",
        "model_name": GEMINI_MODEL,
        "input_tokens": int(usage.get("promptTokenCount", 0) or 0),
        "output_tokens": int(usage.get("candidatesTokenCount", 0) or 0),
        "latency_ms": latency_ms,
    }
    return text, meta


async def _call_openai_compatible_with_meta(
    provider: str,
    endpoint: str,
    api_key: str,
    model: str,
    messages: List[Dict[str, str]],
    max_tokens: int,
    temperature: float,
    response_format: Optional[Dict[str, str]] = None,
) -> Tuple[str, Dict[str, Any]]:
    if not api_key:
        raise RuntimeError(f"Missing API key for provider {provider}")
    payload: Dict[str, Any] = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    if response_format:
        payload["response_format"] = response_format
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

    started = time.monotonic()
    resp = await _post_with_retries(endpoint, headers=headers, json_body=payload)
    latency_ms = round((time.monotonic() - started) * 1000, 1)
    data = resp.json()

    choices = data.get("choices", [])
    if not choices:
        raise RuntimeError("No choices returned from provider")
    content = choices[0].get("message", {}).get("content", "")
    if not isinstance(content, str):
        raise RuntimeError("Invalid response content from provider")
    usage = data.get("usage", {})
    meta = {
        "provider": provider,
        "model_name": model,
        "input_tokens": int(usage.get("prompt_tokens", 0) or 0),
        "output_tokens": int(usage.get("completion_tokens", 0) or 0),
        "latency_ms": latency_ms,
    }
    return content.strip(), meta


async def evaluate_rubric_llm(
    system_prompt: str,
    user_message: str,
    max_tokens: int = 1100,
) -> Dict[str, Any]:
    """
    Structured rubric evaluation helper for Placement Writing Lab.
    NEVER fabricates fallback scores and NEVER logs raw student draft text.
    Returns: {ok, data, provider, model_name, token_usage, error_code}
    """
    provider = _pick_provider()
    if not provider:
        return {
            "ok": False,
            "data": None,
            "provider": None,
            "model_name": None,
            "token_usage": None,
            "error_code": "no_allowed_provider_configured",
        }

    prompt_with_json = f"{system_prompt}\n\n{_JSON_HINT}"
    try:
        if provider == "gemini":
            raw, meta = await _call_gemini_with_meta(
                prompt_with_json, user_message, max_tokens, temperature=0.1, json_mode=True
            )
        elif provider == "openrouter":
            raw, meta = await _call_openai_compatible_with_meta(
                "openrouter",
                "https://openrouter.ai/api/v1/chat/completions",
                OPENROUTER_API_KEY,
                LLM_MODEL,
                [
                    {"role": "system", "content": prompt_with_json},
                    {"role": "user", "content": user_message},
                ],
                max_tokens,
                temperature=0.0,
                response_format={"type": "json_object"},
            )
        else:
            raw, meta = await _call_openai_compatible_with_meta(
                "huggingface",
                "https://router.huggingface.co/v1/chat/completions",
                HF_API_KEY,
                HF_MODEL,
                [
                    {"role": "system", "content": prompt_with_json},
                    {"role": "user", "content": user_message},
                ],
                max_tokens,
                temperature=0.0,
                response_format={"type": "json_object"},
            )

        parsed = _extract_json(raw)
        if parsed is None:
            logger.warning(
                "LLM rubric evaluation returned non-JSON (provider=%s, model=%s, latency_ms=%s)",
                meta["provider"],
                meta["model_name"],
                meta["latency_ms"],
            )
            return {
                "ok": False,
                "data": None,
                "provider": meta["provider"],
                "model_name": meta["model_name"],
                "token_usage": {
                    "input_tokens": meta["input_tokens"],
                    "output_tokens": meta["output_tokens"],
                    "latency_ms": meta["latency_ms"],
                },
                "error_code": "invalid_json_response",
            }

        logger.info(
            "LLM rubric evaluation succeeded (provider=%s, model=%s, in=%s, out=%s, latency_ms=%s)",
            meta["provider"],
            meta["model_name"],
            meta["input_tokens"],
            meta["output_tokens"],
            meta["latency_ms"],
        )
        return {
            "ok": True,
            "data": parsed,
            "provider": meta["provider"],
            "model_name": meta["model_name"],
            "token_usage": {
                "input_tokens": meta["input_tokens"],
                "output_tokens": meta["output_tokens"],
                "latency_ms": meta["latency_ms"],
            },
            "error_code": None,
        }
    except Exception as exc:
        logger.warning(
            "LLM rubric evaluation failed (provider=%s, model=%s, err_type=%s)",
            provider,
            _model_for_provider(provider),
            type(exc).__name__,
        )
        return {
            "ok": False,
            "data": None,
            "provider": provider,
            "model_name": _model_for_provider(provider),
            "token_usage": None,
            "error_code": f"provider_error:{type(exc).__name__}",
        }


def _offline_json(user_message: str) -> Dict[str, Any]:
    return {
        "evaluation_failed": True,
        "feedback": "AI evaluator is currently unavailable. Attempt queued as unscored.",
        "errors": [],
        "suggestions": [],
    }


def _offline_chat() -> str:
    return (
        "I'm your WriteWisely coach. Live AI chat is currently offline; "
        "please continue with your Placement Writing Lab practice tasks."
    )


class LLMService:
    """Compatibility service for mentor/chat routes."""

    async def generate_response(
        self,
        prompt: str,
        max_tokens: Optional[int] = None,
        **_: Any,
    ) -> Dict[str, Any]:
        prompt_lower = (prompt or "").lower()
        provider = _pick_provider()

        if not provider:
            if "classify this user message" in prompt_lower:
                return {"response": "general_query", "confidence": 0.95}
            if "format your response as json" in prompt_lower or "format response as json" in prompt_lower:
                return {
                    "response": json.dumps({
                        "improved_text": "Offline mode: No live AI rewrite.",
                        "improvements": [],
                        "overall_change": "Offline mode.",
                        "goals": [],
                        "daily_target": 45,
                        "reason": "Offline mode.",
                        "tip": "Complete one practice task today.",
                    }),
                    "confidence": 0.7,
                }
            return {"response": _offline_chat(), "confidence": 0.7}

        try:
            messages = [
                {"role": "system", "content": "You are a concise workplace writing coach."},
                {"role": "user", "content": prompt},
            ]
            reply = await call_llm_chat(messages, max_tokens=max_tokens)
            return {"response": reply, "confidence": 0.85}
        except Exception:
            return {"response": _offline_chat(), "confidence": 0.5}

    async def check_text_with_context(
        self,
        text: str,
        user_context: Optional[str] = None,
    ) -> Dict[str, Any]:
        prompt = (
            "Analyze the text and return JSON with an 'errors' array. "
            "Each error should include type, original, correction, explanation, position, and severity. "
            f"User context: {user_context or ''}"
        )
        result = await call_llm(prompt, f"Text: {text}", json_mode=True)
        return {
            "text": text,
            "errors": result.get("errors", []) if isinstance(result, dict) else [],
            "confidence": result.get("confidence", 0.75) if isinstance(result, dict) else 0.5,
        }


async def call_llm(system_prompt: str, user_message: str, json_mode: bool = True) -> dict:
    if json_mode:
        res = await evaluate_rubric_llm(system_prompt, user_message, max_tokens=_DEFAULT_MAX_TOKENS)
        if not res["ok"]:
            return {
                "evaluation_failed": True,
                "error_code": res["error_code"],
                "provider": res["provider"],
                "model_name": res["model_name"],
                "errors": [],
            }
        data = dict(res["data"])
        data["_meta"] = {
            "provider": res["provider"],
            "model_name": res["model_name"],
            "token_usage": res["token_usage"],
        }
        return data

    provider = _pick_provider()
    if not provider:
        return {"text": _offline_chat(), "evaluation_failed": True}
    try:
        if provider == "gemini":
            raw, _ = await _call_gemini_with_meta(
                system_prompt, user_message, _DEFAULT_MAX_TOKENS, _DEFAULT_TEMPERATURE, json_mode=False
            )
            return {"text": raw}
        endpoint = (
            "https://openrouter.ai/api/v1/chat/completions"
            if provider == "openrouter"
            else "https://router.huggingface.co/v1/chat/completions"
        )
        key = OPENROUTER_API_KEY if provider == "openrouter" else HF_API_KEY
        raw, _ = await _call_openai_compatible_with_meta(
            provider,
            endpoint,
            key,
            _model_for_provider(provider),
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            _DEFAULT_MAX_TOKENS,
            _DEFAULT_TEMPERATURE,
        )
        return {"text": raw}
    except Exception:
        return {"text": _offline_chat(), "evaluation_failed": True}


async def call_llm_chat(messages: list, max_tokens: Optional[int] = None) -> str:
    provider = _pick_provider()
    if not provider:
        return _offline_chat()
    tokens = max_tokens if isinstance(max_tokens, int) and max_tokens > 0 else _DEFAULT_MAX_TOKENS
    try:
        if provider == "gemini":
            raw, _ = await _call_gemini_with_meta(
                "", _messages_to_prompt(messages), tokens, _DEFAULT_TEMPERATURE, json_mode=False
            )
            return raw
        endpoint = (
            "https://openrouter.ai/api/v1/chat/completions"
            if provider == "openrouter"
            else "https://router.huggingface.co/v1/chat/completions"
        )
        key = OPENROUTER_API_KEY if provider == "openrouter" else HF_API_KEY
        raw, _ = await _call_openai_compatible_with_meta(
            provider,
            endpoint,
            key,
            _model_for_provider(provider),
            messages,
            tokens,
            _DEFAULT_TEMPERATURE,
        )
        return raw
    except Exception:
        return _offline_chat()
