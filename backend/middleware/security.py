"""
middleware/security.py — HTTP Security Headers & Sliding-Window Rate Limiting
Protects auth/OTP/LLM endpoints against brute-force and token-burn abuse.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Deque, Dict, Tuple

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach standard defense-in-depth HTTP security headers to all responses."""

    def __init__(self, app, *, is_production: bool = False):
        super().__init__(app)
        self.is_production = is_production

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        response.headers.setdefault("X-XSS-Protection", "0")
        if self.is_production:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Lightweight in-memory sliding-window rate limiter per client IP and route tier.
    Tiers:
    - auth: login, signup, OTP, password reset (strict anti-brute-force)
    - ai: practice submit/check, chat, checker (protects LLM quota & CPU)
    - default: all other API routes
    """

    def __init__(
        self,
        app,
        *,
        enabled: bool = True,
        auth_rpm: int = 20,
        ai_rpm: int = 45,
        default_rpm: int = 180,
    ):
        super().__init__(app)
        self.enabled = enabled
        self.limits = {
            "auth": (auth_rpm, 60.0),
            "ai": (ai_rpm, 60.0),
            "default": (default_rpm, 60.0),
        }
        self._buckets: Dict[Tuple[str, str], Deque[float]] = defaultdict(deque)
        self._last_gc = time.monotonic()

    @staticmethod
    def _classify_path(path: str) -> str:
        if path.startswith("/api/auth/") and any(
            k in path
            for k in ("login", "signup", "verify-otp", "resend-otp", "forgot-password", "reset-password")
        ):
            return "auth"
        if path.startswith(("/api/practice/submit", "/api/practice/check", "/api/chat", "/api/checker")):
            return "ai"
        return "default"

    @staticmethod
    def _client_ip(request: Request) -> str:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
        if request.client and request.client.host:
            return request.client.host
        return "unknown"

    def _gc_stale(self, now: float) -> None:
        if now - self._last_gc < 120.0:
            return
        self._last_gc = now
        stale_keys = [k for k, dq in self._buckets.items() if not dq or (now - dq[-1]) > 120.0]
        for k in stale_keys:
            self._buckets.pop(k, None)

    async def dispatch(self, request: Request, call_next):
        if not self.enabled or request.url.path in ("/", "/health", "/docs", "/openapi.json"):
            return await call_next(request)

        now = time.monotonic()
        self._gc_stale(now)

        tier = self._classify_path(request.url.path)
        limit, window = self.limits[tier]
        key = (self._client_ip(request), tier)
        bucket = self._buckets[key]

        cutoff = now - window
        while bucket and bucket[0] < cutoff:
            bucket.popleft()

        if len(bucket) >= limit:
            retry_after = max(1, int(window - (now - bucket[0])) + 1)
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests. Please wait a moment and retry."},
                headers={"Retry-After": str(retry_after)},
            )

        bucket.append(now)
        return await call_next(request)
