"""
main.py — WriteWisely Backend Entry Point (Production-Hardened)
Run: uvicorn main:app --reload
"""

import asyncio
import logging
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError

from config import (
    ALLOWED_ORIGINS,
    RATE_LIMIT_AI_RPM,
    RATE_LIMIT_AUTH_RPM,
    RATE_LIMIT_DEFAULT_RPM,
    RATE_LIMIT_ENABLED,
    RATE_LIMIT_KEY_PREFIX,
    RATE_LIMIT_REDIS_COOLDOWN_SECONDS,
    RATE_LIMIT_REDIS_TIMEOUT_SECONDS,
    RATE_LIMIT_TRUST_PROXY_HEADERS,
    REDIS_URL,
    close_db,
    connect_db,
    get_db,
    secret_manager,
)
from middleware.security import (
    RateLimitMiddleware,
    SecurityHeadersMiddleware,
    close_rate_limit_stores,
)
from routes import (
    ai_lab,
    analytics,
    auth,
    chat,
    checker,
    instructor,
    learning,
    notifications,
    practice,
    project,
)
from services.llm_service import close_llm_client

logger = logging.getLogger("writewisely.app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await connect_db()
    # Warm up local NLP engine off the event loop so first user request is instant
    try:
        from services.local_grammar_engine import get_engine
        asyncio.create_task(asyncio.to_thread(get_engine))
    except Exception:
        pass
    try:
        yield
    finally:
        await close_rate_limit_stores()
        await close_llm_client()
        await close_db()


# ─── Create App ────────────────────────────────────────────────
app = FastAPI(
    title="WriteWisely API",
    description="Placement Writing Lab & AI Writing Coach — Backend API",
    version="2.0.0",
    lifespan=lifespan,
)

# ─── Middleware Stack (Starlette executes LIFO: last added runs first on ingress) ──
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    RateLimitMiddleware,
    enabled=RATE_LIMIT_ENABLED,
    auth_rpm=RATE_LIMIT_AUTH_RPM,
    ai_rpm=RATE_LIMIT_AI_RPM,
    default_rpm=RATE_LIMIT_DEFAULT_RPM,
    redis_url=REDIS_URL,
    key_prefix=RATE_LIMIT_KEY_PREFIX,
    redis_timeout=RATE_LIMIT_REDIS_TIMEOUT_SECONDS,
    redis_cooldown=RATE_LIMIT_REDIS_COOLDOWN_SECONDS,
    trust_proxy_headers=RATE_LIMIT_TRUST_PROXY_HEADERS,
)
# Register SecurityHeadersMiddleware outside RateLimitMiddleware so 429 responses also carry CSP/security headers
app.add_middleware(SecurityHeadersMiddleware, is_production=secret_manager.is_production)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    expose_headers=[
        "Retry-After",
        "X-RateLimit-Limit",
        "X-RateLimit-Remaining",
        "X-RateLimit-Reset",
    ],
)


@app.exception_handler(PyMongoError)
async def mongo_exception_handler(request: Request, exc: PyMongoError):
    return JSONResponse(
        status_code=503,
        content={"detail": "Database unavailable. Please ensure MongoDB is running and retry."},
    )


# ─── Register Routes ──────────────────────────────────────────
app.include_router(auth.router, prefix="/api/auth", tags=["Auth"])
app.include_router(ai_lab.router, prefix="/api/ai-learning", tags=["AI Communication Lab"])
app.include_router(learning.router, prefix="/api/learning", tags=["Learning"])
app.include_router(practice.router, prefix="/api/practice", tags=["Practice"])
app.include_router(instructor.router, prefix="/api/instructor", tags=["Instructor"])
app.include_router(project.router, prefix="/api/project", tags=["Project"])
app.include_router(chat.router, prefix="/api/chat", tags=["Chat"])
app.include_router(checker.router, prefix="/api/checker", tags=["Checker"])
app.include_router(analytics.router, prefix="/api/analytics", tags=["Analytics"])
app.include_router(notifications.router, prefix="/api/notifications", tags=["Notifications"])


# ─── Health & Readiness Checks ─────────────────────────────────
@app.get("/", tags=["Health"])
async def root():
    return {
        "app": "WriteWisely API",
        "status": "running",
        "version": "2.0.0",
    }


@app.get("/health", tags=["Health"])
async def health():
    return {"status": "healthy"}


@app.get("/health/ready", tags=["Health"])
async def readiness():
    try:
        db = get_db()
        await db.command("ping")
        return {"status": "ready", "database": "connected"}
    except Exception:
        return JSONResponse(
            status_code=503,
            content={"status": "degraded", "database": "unavailable"},
        )


if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
