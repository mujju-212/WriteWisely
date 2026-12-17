"""
middleware/security.py — HTTP Security Headers, Strict CSP & Distributed Sliding-Window Rate Limiting

Features:
- Defense-in-depth HTTP security headers + strict Content-Security-Policy (zero external script CDNs).
- Dual-backend sliding-window rate limiter:
  * Redis backend (redis.asyncio atomic ZSET pipeline) when REDIS_URL is configured and reachable.
  * Automatic graceful fallback + cooldown circuit-breaker to in-memory sliding window when Redis
    is unset or temporarily unreachable.
- Standard X-RateLimit-Limit, X-RateLimit-Remaining, X-RateLimit-Reset, and Retry-After headers.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any, Deque, Dict, List, Optional, Tuple

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

try:
    import redis.asyncio as aioredis
    from redis.exceptions import RedisError
except ImportError:  # pragma: no cover - optional dependency fallback
    aioredis = None  # type: ignore[assignment]
    RedisError = Exception  # type: ignore[misc, assignment]

logger = logging.getLogger("writewisely.security")

# Track active Redis stores so FastAPI lifespan can close pools cleanly on shutdown
_ACTIVE_REDIS_STORES: List["RedisSlidingWindowStore"] = []

DEFAULT_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com data:; "
    "img-src 'self' data: blob:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "object-src 'none'"
)


async def close_rate_limit_stores() -> None:
    """Close all active Redis rate-limiter connection pools on application shutdown."""
    for store in list(_ACTIVE_REDIS_STORES):
        try:
            await store.close()
        except Exception as exc:
            logger.debug("Error closing Redis rate-limit store: %s", exc)
    _ACTIVE_REDIS_STORES.clear()


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach standard defense-in-depth HTTP security headers and strict CSP to all responses."""

    def __init__(
        self,
        app,
        *,
        is_production: bool = False,
        csp_policy: str = DEFAULT_CSP,
    ):
        super().__init__(app)
        self.is_production = is_production
        self.csp_policy = csp_policy

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        response.headers.setdefault("X-XSS-Protection", "0")
        # Keep Swagger/ReDoc functional while enforcing strict CSP on all app & API routes
        if self.csp_policy and not request.url.path.startswith(("/docs", "/redoc")):
            response.headers.setdefault("Content-Security-Policy", self.csp_policy)
        if self.is_production:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    limit: int
    remaining: int
    reset_at: int      # Unix epoch seconds
    retry_after: int   # Seconds (>= 1 when denied, 0 when allowed)
    backend: str       # "redis" | "memory"


class InMemorySlidingWindowStore:
    """Single-process sliding-window rate-limit store using monotonic clock."""

    def __init__(self) -> None:
        self._buckets: Dict[Tuple[str, str], Deque[float]] = defaultdict(deque)
        self._last_gc = time.monotonic()

    def _gc_stale(self, now: float) -> None:
        if now - self._last_gc < 120.0:
            return
        self._last_gc = now
        stale_keys = [k for k, dq in self._buckets.items() if not dq or (now - dq[-1]) > 120.0]
        for k in stale_keys:
            self._buckets.pop(k, None)

    def check(self, client_id: str, tier: str, limit: int, window: float) -> RateLimitResult:
        now = time.monotonic()
        wall_now = time.time()
        self._gc_stale(now)

        bucket = self._buckets[(client_id, tier)]
        cutoff = now - window
        while bucket and bucket[0] < cutoff:
            bucket.popleft()

        if len(bucket) >= limit:
            retry_after = max(1, int(window - (now - bucket[0])) + 1)
            reset_at = int(wall_now + retry_after)
            return RateLimitResult(
                allowed=False,
                limit=limit,
                remaining=0,
                reset_at=reset_at,
                retry_after=retry_after,
                backend="memory",
            )

        bucket.append(now)
        remaining = max(0, limit - len(bucket))
        oldest_age = now - bucket[0]
        reset_at = int(wall_now + max(1.0, window - oldest_age))
        return RateLimitResult(
            allowed=True,
            limit=limit,
            remaining=remaining,
            reset_at=reset_at,
            retry_after=0,
            backend="memory",
        )


class RedisSlidingWindowStore:
    """
    Distributed sliding-window rate-limit store backed by Redis Sorted Sets (ZSET).

    Uses an atomic MULTI/EXEC pipeline (ZREMRANGEBYSCORE + ZADD + ZCARD + EXPIRE) with
    wall-clock timestamps so multiple backend workers/replicas share exact rate limits.
    Includes a short socket timeout and circuit-breaker cooldown for automatic fallback.
    """

    def __init__(
        self,
        redis_url: str = "",
        *,
        key_prefix: str = "ww:rl",
        timeout_seconds: float = 0.5,
        cooldown_seconds: float = 30.0,
        client: Any = None,
    ) -> None:
        self.redis_url = (redis_url or "").strip()
        self.key_prefix = key_prefix.strip(":") or "ww:rl"
        self.timeout_seconds = max(0.05, float(timeout_seconds))
        self.cooldown_seconds = max(1.0, float(cooldown_seconds))
        self._client = client
        self._owns_client = client is None
        self._unavailable_until: float = 0.0
        self._last_warn_at: float = 0.0

    @property
    def configured(self) -> bool:
        return self._client is not None or bool(self.redis_url and aioredis is not None)

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not self.redis_url or aioredis is None:
            return None
        self._client = aioredis.Redis.from_url(
            self.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=self.timeout_seconds,
            socket_timeout=self.timeout_seconds,
            retry_on_timeout=False,
            health_check_interval=30,
        )
        return self._client

    def _trip_circuit_breaker(self, exc: Exception) -> None:
        now_mono = time.monotonic()
        self._unavailable_until = now_mono + self.cooldown_seconds
        if now_mono - self._last_warn_at >= self.cooldown_seconds:
            self._last_warn_at = now_mono
            logger.warning(
                "Redis rate limiter unavailable (%s); falling back to in-memory store for %.0fs.",
                exc,
                self.cooldown_seconds,
            )

    async def check(
        self, client_id: str, tier: str, limit: int, window: float
    ) -> Optional[RateLimitResult]:
        if not self.configured:
            return None
        if time.monotonic() < self._unavailable_until:
            return None

        client = self._get_client()
        if client is None:
            return None

        now = time.time()
        now_ms = int(now * 1000)
        cutoff = now - window
        redis_key = f"{self.key_prefix}:{tier}:{client_id}"
        member = f"{now_ms}:{uuid.uuid4().hex}"
        ttl_seconds = max(1, int(window) + 1)

        try:
            async with client.pipeline(transaction=True) as pipe:
                pipe.zremrangebyscore(redis_key, 0, cutoff)
                pipe.zadd(redis_key, {member: now})
                pipe.zcard(redis_key)
                pipe.expire(redis_key, ttl_seconds)
                results = await asyncio.wait_for(
                    pipe.execute(), timeout=self.timeout_seconds * 2.0
                )

            count = int(results[2])

            if count > limit:
                # Remove the rejected request so denied bursts do not extend the window
                try:
                    await asyncio.wait_for(
                        client.zrem(redis_key, member), timeout=self.timeout_seconds
                    )
                except Exception:
                    pass

                oldest_score = cutoff
                try:
                    oldest = await asyncio.wait_for(
                        client.zrange(redis_key, 0, 0, withscores=True),
                        timeout=self.timeout_seconds,
                    )
                    if oldest and len(oldest[0]) >= 2:
                        oldest_score = float(oldest[0][1])
                except Exception:
                    pass

                retry_after = max(1, int(window - (now - oldest_score)) + 1)
                reset_at = int(max(now + 1, oldest_score + window))
                return RateLimitResult(
                    allowed=False,
                    limit=limit,
                    remaining=0,
                    reset_at=reset_at,
                    retry_after=retry_after,
                    backend="redis",
                )

            remaining = max(0, limit - count)
            reset_at = int(now + window)
            return RateLimitResult(
                allowed=True,
                limit=limit,
                remaining=remaining,
                reset_at=reset_at,
                retry_after=0,
                backend="redis",
            )
        except (RedisError, OSError, asyncio.TimeoutError, Exception) as exc:
            self._trip_circuit_breaker(exc)
            return None

    async def close(self) -> None:
        if self._client is not None and self._owns_client:
            close_fn = getattr(self._client, "aclose", None) or getattr(self._client, "close", None)
            if close_fn is not None:
                res = close_fn()
                if asyncio.iscoroutine(res):
                    await res
            self._client = None


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Sliding-window rate limiter per client IP and route tier with optional Redis backend.

    Tiers:
    - auth: login, signup, OTP, password reset (strict anti-brute-force)
    - ai: practice submit/check, chat, checker (protects LLM quota & CPU)
    - default: all other API routes
    """

    EXEMPT_PATHS = ("/", "/health", "/health/ready", "/docs", "/redoc", "/openapi.json")

    def __init__(
        self,
        app,
        *,
        enabled: bool = True,
        auth_rpm: int = 20,
        ai_rpm: int = 45,
        default_rpm: int = 180,
        redis_url: str = "",
        key_prefix: str = "ww:rl",
        redis_timeout: float = 0.5,
        redis_cooldown: float = 30.0,
        trust_proxy_headers: bool = True,
        redis_store: Optional[RedisSlidingWindowStore] = None,
    ):
        super().__init__(app)
        self.enabled = enabled
        self.trust_proxy_headers = trust_proxy_headers
        self.limits = {
            "auth": (auth_rpm, 60.0),
            "ai": (ai_rpm, 60.0),
            "default": (default_rpm, 60.0),
        }
        self._memory_store = InMemorySlidingWindowStore()
        if redis_store is not None:
            self._redis_store: Optional[RedisSlidingWindowStore] = redis_store
        elif redis_url:
            self._redis_store = RedisSlidingWindowStore(
                redis_url=redis_url,
                key_prefix=key_prefix,
                timeout_seconds=redis_timeout,
                cooldown_seconds=redis_cooldown,
            )
            _ACTIVE_REDIS_STORES.append(self._redis_store)
        else:
            self._redis_store = None

    @staticmethod
    def _classify_path(path: str) -> str:
        if path.startswith("/api/auth/") and any(
            k in path
            for k in (
                "login",
                "signup",
                "verify-otp",
                "resend-otp",
                "forgot-password",
                "reset-password",
            )
        ):
            return "auth"
        if path.startswith(
            (
                "/api/practice/submit",
                "/api/practice/check",
                "/api/chat",
                "/api/checker",
                "/api/ai-learning/attempts",
            )
        ) or (
            path.startswith("/api/project/")
            and path.endswith(("/continue", "/improve", "/rewrite"))
        ):
            return "ai"
        return "default"

    def _client_ip(self, request: Request) -> str:
        if self.trust_proxy_headers:
            forwarded = request.headers.get("x-forwarded-for")
            if forwarded:
                first_ip = forwarded.split(",")[0].strip()
                if first_ip:
                    return first_ip
        if request.client and request.client.host:
            return request.client.host
        return "unknown"

    async def _evaluate_limit(
        self, client_id: str, tier: str, limit: int, window: float
    ) -> RateLimitResult:
        if self._redis_store is not None:
            redis_result = await self._redis_store.check(client_id, tier, limit, window)
            if redis_result is not None:
                return redis_result
        return self._memory_store.check(client_id, tier, limit, window)

    async def dispatch(self, request: Request, call_next):
        if not self.enabled or request.url.path in self.EXEMPT_PATHS:
            return await call_next(request)

        tier = self._classify_path(request.url.path)
        limit, window = self.limits[tier]
        client_id = self._client_ip(request)
        result = await self._evaluate_limit(client_id, tier, limit, window)

        rate_headers = {
            "X-RateLimit-Limit": str(result.limit),
            "X-RateLimit-Remaining": str(result.remaining),
            "X-RateLimit-Reset": str(result.reset_at),
        }

        if not result.allowed:
            rate_headers["Retry-After"] = str(result.retry_after)
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests. Please wait a moment and retry."},
                headers=rate_headers,
            )

        response = await call_next(request)
        for header_name, header_val in rate_headers.items():
            response.headers[header_name] = header_val
        return response
