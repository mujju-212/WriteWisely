"""
config.py — Single config file for WriteWisely Backend
Handles: Environment variables, SecretManager, MongoDB pooling & indexes, JWT, Password hashing
"""

import os
import asyncio
import logging
import subprocess
import shutil
from datetime import datetime, timedelta
import uuid
from pathlib import Path
from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient
from jose import JWTError, jwt
from fastapi import HTTPException
import bcrypt

from services.secrets_manager import SecretManager, SecretConfigurationError

logger = logging.getLogger("writewisely.config")

# Load .env (prefer backend/.env, then workspace root .env)
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
load_dotenv(BASE_DIR.parent / ".env")


def _env(name: str, default: str = "") -> str:
    value = os.getenv(name, default)
    if isinstance(value, str):
        return value.strip()
    return value


def _env_bool(name: str, default: bool = False) -> bool:
    raw = _env(name, "true" if default else "false").lower()
    return raw in {"1", "true", "yes", "on"}


def _env_list(name: str, default: str = "") -> list[str]:
    raw = _env(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


# ─── Environment & Secrets Manager ────────────────────────────
APP_ENV = _env("APP_ENV", "development").lower()
secret_manager = SecretManager(app_env=APP_ENV)

MONGODB_URL = secret_manager.get_secret(
    "MONGODB_URL", default="mongodb://localhost:27017/writewisely", required_in_prod=True
)
JWT_SECRET = secret_manager.get_secret(
    "JWT_SECRET",
    required_in_prod=True,
    min_length=32,
    generate_ephemeral_in_dev=True,
)
JWT_ALGORITHM = _env("JWT_ALGORITHM", "HS256")
JWT_EXPIRY_HOURS = int(_env("JWT_EXPIRY_HOURS", "24"))

GEMINI_API_KEY = secret_manager.get_secret("GEMINI_API_KEY", default="")
GEMINI_MODEL = _env("GEMINI_MODEL", "gemini-2.5-flash-lite")

OPENROUTER_API_KEY = secret_manager.get_secret("OPENROUTER_API_KEY", default="")
LLM_MODEL = _env("LLM_MODEL", "google/gemma-3-12b-it:free")

HF_API_KEY = secret_manager.get_secret("HF_API_KEY", default="")
HF_MODEL = _env("HF_MODEL", "meta-llama/Llama-3.2-1B-Instruct")

# Strict provider allowlist: in production, default to Gemini only to prevent silent unapproved fallbacks
_default_providers = "gemini" if secret_manager.is_production else "gemini,openrouter,hf"
ALLOWED_LLM_PROVIDERS = [p.lower() for p in _env_list("ALLOWED_LLM_PROVIDERS", _default_providers)]
LLM_MAX_CONCURRENCY = int(_env("LLM_MAX_CONCURRENCY", "12"))

MAILERSEND_API_KEY = secret_manager.get_secret("MAILERSEND_API_KEY", default="")
MAILERSEND_DOMAIN = _env("MAILERSEND_DOMAIN", "")
SENDER_EMAIL = _env("SENDER_EMAIL", "")
SENDER_NAME = _env("SENDER_NAME", "WriteWisely")

# OTP dev fallback is strictly forbidden in production
ALLOW_OTP_DEV_FALLBACK = _env_bool("ALLOW_OTP_DEV_FALLBACK", not secret_manager.is_production)
if secret_manager.is_production and ALLOW_OTP_DEV_FALLBACK:
    raise SecretConfigurationError("ALLOW_OTP_DEV_FALLBACK must be false in production.")

# Privacy / DPDP guardrail: never collect student drafts for training unless explicitly opted in
ALLOW_TRAINING_DATA_COLLECTION = _env_bool("ALLOW_TRAINING_DATA_COLLECTION", False)

# Instructor provisioning secret (invite code verified in constant time)
INSTRUCTOR_INVITE_CODE = secret_manager.get_secret("INSTRUCTOR_INVITE_CODE", default="")
ALLOW_GLOBAL_INSTRUCTOR_INVITE_CODE = os.getenv("ALLOW_GLOBAL_INSTRUCTOR_INVITE_CODE", "true" if not secret_manager.is_production else "false").lower() == "true"

# Pilot unit-economics quotas (set <= 0 to disable cap)
PILOT_MAX_SEATS_PER_COHORT = int(_env("PILOT_MAX_SEATS_PER_COHORT", "50"))
PILOT_MAX_REVIEWS_PER_LEARNER = int(_env("PILOT_MAX_REVIEWS_PER_LEARNER", "12"))
# Hard LLM provider invocation ceilings (counts ALL attempted provider calls, including retries/unscored)
PILOT_MAX_PROVIDER_CALLS_PER_LEARNER = int(_env("PILOT_MAX_PROVIDER_CALLS_PER_LEARNER", "20"))
PILOT_MAX_PROVIDER_CALLS_PER_COHORT = int(_env("PILOT_MAX_PROVIDER_CALLS_PER_COHORT", "1000"))
# Explicit cohort reporting timezone (prevents local-vs-UTC midnight drift)
REPORTING_TIMEZONE = _env("REPORTING_TIMEZONE", "Asia/Kolkata")
# DPDP / Pilot draft retention in days (0 = disabled; e.g. 90 for automatic TTL expiry)
DRAFT_RETENTION_DAYS = int(_env("DRAFT_RETENTION_DAYS", "0"))

# CORS & Security
ALLOWED_ORIGINS = _env_list(
    "ALLOWED_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000",
)
RATE_LIMIT_ENABLED = _env_bool("RATE_LIMIT_ENABLED", True)
REDIS_URL = secret_manager.get_secret("REDIS_URL", default="")
RATE_LIMIT_KEY_PREFIX = _env("RATE_LIMIT_KEY_PREFIX", "ww:rl")
RATE_LIMIT_REDIS_TIMEOUT_SECONDS = float(_env("RATE_LIMIT_REDIS_TIMEOUT_SECONDS", "0.5"))
RATE_LIMIT_REDIS_COOLDOWN_SECONDS = float(_env("RATE_LIMIT_REDIS_COOLDOWN_SECONDS", "30.0"))
RATE_LIMIT_AUTH_RPM = int(_env("RATE_LIMIT_AUTH_RPM", "20"))
RATE_LIMIT_AI_RPM = int(_env("RATE_LIMIT_AI_RPM", "45"))
RATE_LIMIT_DEFAULT_RPM = int(_env("RATE_LIMIT_DEFAULT_RPM", "180"))
RATE_LIMIT_TRUST_PROXY_HEADERS = _env_bool("RATE_LIMIT_TRUST_PROXY_HEADERS", False)

# Local Mongo Recovery & Pool Sizing
USE_IN_MEMORY_DB = _env_bool("USE_IN_MEMORY_DB", False)
if secret_manager.is_production and USE_IN_MEMORY_DB:
    raise SecretConfigurationError("USE_IN_MEMORY_DB must be false in production.")

AUTO_START_LOCAL_MONGO = _env_bool("AUTO_START_LOCAL_MONGO", not secret_manager.is_production)
LOCAL_MONGO_DBPATH = _env("LOCAL_MONGO_DBPATH", "")
MONGO_MAX_POOL_SIZE = int(_env("MONGO_MAX_POOL_SIZE", "50"))
MONGO_MIN_POOL_SIZE = int(_env("MONGO_MIN_POOL_SIZE", "5"))

# ─── MongoDB Connection ───────────────────────────────────────
client: AsyncIOMotorClient = None
db = None
_local_mongo_process = None


def _is_localhost_mongo_url(url: str) -> bool:
    """Return true when DB url points to localhost MongoDB."""
    lower = (url or "").strip().lower()
    return lower.startswith("mongodb://localhost") or lower.startswith("mongodb://127.0.0.1")


def _find_mongod_executable() -> str | None:
    """Locate mongod executable from PATH or common Windows install locations."""
    from_path = shutil.which("mongod")
    if from_path:
        return from_path

    if os.name == "nt":
        mongo_server_root = Path("C:/Program Files/MongoDB/Server")
        if mongo_server_root.exists():
            candidates = sorted(mongo_server_root.glob("*/bin/mongod.exe"), reverse=True)
            if candidates:
                return str(candidates[0])

    return None


def _resolve_local_mongo_dbpath() -> Path:
    """Resolve the dbpath for local mongod auto-start."""
    if LOCAL_MONGO_DBPATH:
        candidate = Path(LOCAL_MONGO_DBPATH)
        if not candidate.is_absolute():
            candidate = BASE_DIR / candidate
        return candidate

    recovered_candidate = BASE_DIR / ".mongo-data-recovered"
    if recovered_candidate.exists():
        return recovered_candidate

    return BASE_DIR / ".mongo-data"


async def _wait_for_mongo_ready(url: str, attempts: int = 10, delay_seconds: float = 0.5) -> bool:
    """Poll MongoDB until ping succeeds or attempts are exhausted."""
    for _ in range(attempts):
        probe_client = AsyncIOMotorClient(url, serverSelectionTimeoutMS=1500)
        try:
            await probe_client.admin.command("ping")
            probe_client.close()
            return True
        except Exception:
            probe_client.close()
            await asyncio.sleep(delay_seconds)
    return False


async def _try_start_local_mongo() -> bool:
    """Start a local mongod process for dev if localhost Mongo is unavailable."""
    global _local_mongo_process

    if not AUTO_START_LOCAL_MONGO:
        return False
    if not _is_localhost_mongo_url(MONGODB_URL):
        return False

    if await _wait_for_mongo_ready(MONGODB_URL, attempts=1, delay_seconds=0):
        return True

    mongod_executable = _find_mongod_executable()
    if not mongod_executable:
        logger.warning("mongod executable not found; cannot auto-start local MongoDB.")
        return False

    data_dir = _resolve_local_mongo_dbpath()
    log_dir = BASE_DIR / ".mongo-log"
    log_path = log_dir / "mongod-local.log"
    data_dir.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)

    command = [
        mongod_executable,
        "--dbpath", str(data_dir),
        "--logpath", str(log_path),
        "--bind_ip", "127.0.0.1",
        "--port", "27017",
    ]

    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    try:
        _local_mongo_process = subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
    except Exception as e:
        logger.warning("Failed to launch local mongod process: %s", e)
        return False

    ready = await _wait_for_mongo_ready(MONGODB_URL, attempts=12, delay_seconds=0.5)
    if ready:
        logger.info("Auto-started local MongoDB using %s", mongod_executable)
        return True

    logger.warning("Local mongod process started but did not become ready.")
    return False


async def connect_db():
    """Connect to MongoDB (or in-memory mongomock-motor in dev/test when USE_IN_MEMORY_DB=true)."""
    global client, db
    if USE_IN_MEMORY_DB:
        from mongomock_motor import AsyncMongoMockClient
        client = AsyncMongoMockClient()
        db = client.writewisely
        await db.users.create_index("email", unique=True)
        await db.users.create_index("cohort_id")
        await db.practice_records.create_index([("user_id", 1), ("submitted_at", -1)])
        await db.practice_records.create_index([("cohort_id", 1), ("review_status", 1)])
        if DRAFT_RETENTION_DAYS > 0:
            await db.practice_records.create_index(
                "submitted_at",
                expireAfterSeconds=DRAFT_RETENTION_DAYS * 86400,
                name="practice_records_submitted_at_ttl",
            )
        print("[OK] Connected to in-memory test MongoDB (mongomock-motor)")
        return

    attempted_local_autostart = False

    for attempt in range(1, 4):
        try:
            client = AsyncIOMotorClient(
                MONGODB_URL,
                serverSelectionTimeoutMS=5000,
                connectTimeoutMS=5000,
                socketTimeoutMS=15000,
                maxPoolSize=MONGO_MAX_POOL_SIZE,
                minPoolSize=MONGO_MIN_POOL_SIZE,
                maxIdleTimeMS=30000,
                retryWrites=True,
            )
            db = client.writewisely

            # Test connection
            await client.admin.command("ping")

            # Create indexes (idempotent)
            await db.users.create_index("email", unique=True)
            await db.users.create_index("cohort_id")
            await db.users.create_index("app_role")
            await db.otp_store.create_index("email")
            await db.otp_store.create_index("expires_at", expireAfterSeconds=0)
            await db.learning_progress.create_index([("user_id", 1), ("level_number", 1)])
            await db.error_patterns.create_index([("user_id", 1), ("frequency", -1)])
            await db.practice_records.create_index([("user_id", 1), ("submitted_at", -1)])
            await db.practice_records.create_index([("user_id", 1), ("task_id", 1), ("submitted_at", -1)])
            await db.practice_records.create_index([("user_id", 1), ("review_status", 1), ("submitted_at", -1)])
            await db.practice_records.create_index([("cohort_id", 1), ("review_status", 1), ("submitted_at", -1)])
            await db.practice_records.create_index("parent_submission_id")
            if DRAFT_RETENTION_DAYS > 0:
                await db.practice_records.create_index(
                    "submitted_at",
                    expireAfterSeconds=DRAFT_RETENTION_DAYS * 86400,
                    name="practice_records_submitted_at_ttl",
                )
            await db.projects.create_index([("user_id", 1), ("updated_at", -1)])
            await db.chat_history.create_index([("user_id", 1), ("updated_at", -1)])
            await db.chat_history.create_index([("user_id", 1), ("title", 1)])
            await db.badges.create_index("user_id")
            await db.notifications.create_index([("user_id", 1), ("created_at", -1)])
            await db.notifications.create_index([("user_id", 1), ("read", 1)])
            await db.daily_stats.create_index([("user_id", 1), ("date", 1)], unique=True, background=True)
            await db.weekly_stats.create_index([("user_id", 1), ("week_start", 1)], unique=True, background=True)
            await db.monthly_stats.create_index([("user_id", 1), ("month", 1), ("year", 1)], unique=True, background=True)
            await db.cohorts.create_index("cohort_id", unique=True)
            await db.ai_lab_attempts.create_index([("user_id", 1), ("mission_id", 1), ("updated_at", -1)])
            await db.ai_lab_attempts.create_index([("cohort_id", 1), ("mission_id", 1), ("updated_at", -1)])
            await db.ai_lab_runs.create_index([("user_id", 1), ("attempt_id", 1), ("created_at", 1)])
            await db.ai_lab_patterns.create_index([("user_id", 1), ("updated_at", -1)])
            await db.learning_interests.create_index("user_id", unique=True)
            await db.provider_invocations.create_index([("user_id", 1), ("scope", 1), ("created_at", -1)])
            await db.provider_invocations.create_index([("cohort_id", 1), ("scope", 1), ("created_at", -1)])
            await db.instructor_invites.create_index("token_hash", unique=True)
            await db.instructor_invites.create_index("expires_at")

            print("[OK] Connected to MongoDB")
            return
        except Exception as e:
            print(f"[WARN] MongoDB connection attempt {attempt}/3 failed: {e}")

            if not attempted_local_autostart:
                attempted_local_autostart = True
                started = await _try_start_local_mongo()
                if started:
                    print("[INFO] Retrying MongoDB connection after local auto-start.")
                    continue

            if attempt < 3:
                await asyncio.sleep(2)

    print("[ERROR] Could not connect to MongoDB after 3 attempts. API will return 503 for DB operations.")
    db = None


async def close_db():
    """Close MongoDB connection on app shutdown."""
    global client
    if client:
        client.close()
        print("[INFO] MongoDB connection closed")


def get_db():
    """Get database instance. Raises HTTP 503 if DB is not connected."""
    if db is None:
        raise HTTPException(
            status_code=503,
            detail="Database unavailable. Please try again in a moment.",
        )
    return db


# ─── JWT Token Management ─────────────────────────────────────
def generate_session_id() -> str:
    """Generate a unique session identifier."""
    return uuid.uuid4().hex


def create_jwt_token(user_id: str, session_id: str, app_role: str = "learner", cohort_id: str = "") -> str:
    """Create a JWT token for a user session with RBAC role claim."""
    now = datetime.utcnow()
    expire = now + timedelta(hours=JWT_EXPIRY_HOURS)
    payload = {
        "sub": str(user_id),
        "sid": session_id,
        "role": app_role or "learner",
        "cohort_id": cohort_id or "",
        "exp": expire,
        "iat": now,
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def verify_jwt_token(token: str) -> dict:
    """Verify JWT token and return decoded payload. Raises JWTError if invalid."""
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = payload.get("sub")
        session_id = payload.get("sid")
        if user_id is None:
            raise JWTError("No user_id in token")
        if session_id is None:
            raise JWTError("No session_id in token")
        return payload
    except JWTError:
        raise


# ─── Password Hashing ─────────────────────────────────────────
def hash_password(password: str) -> str:
    """Hash a password using bcrypt."""
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against its hash."""
    return bcrypt.checkpw(
        plain_password.encode("utf-8"),
        hashed_password.encode("utf-8"),
    )
