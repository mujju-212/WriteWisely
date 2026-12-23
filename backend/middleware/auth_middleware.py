"""
middleware/auth_middleware.py — JWT Authentication & RBAC Dependencies
Usage:
  user = Depends(get_current_user)
  instructor = Depends(require_instructor)
"""

from typing import Callable
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from bson import ObjectId
from bson.errors import InvalidId
from config import verify_jwt_token, get_db
from jose import JWTError
from pymongo.errors import PyMongoError

security = HTTPBearer()

CONSENT_ALLOWLIST_PATHS = {
    "/api/auth/confirm-consent",
    "/api/auth/profile",
    "/api/auth/logout",
    "/api/auth/delete-account",
    "/api/auth/change-password",
    "/api/analytics/export",
}


async def get_current_user(request: Request, credentials: HTTPAuthorizationCredentials = Depends(security)):
    """
    Extract and verify JWT token from Authorization header.
    Returns the user document (without password_hash), including normalized app_role and cohort_id.
    Raises 401 if token/session is invalid, 403 if email is unverified.
    """
    token = credentials.credentials

    try:
        payload = verify_jwt_token(token)
        user_id = payload.get("sub")
        session_id = payload.get("sid")
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        object_id = ObjectId(user_id)
    except (InvalidId, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload",
            headers={"WWW-Authenticate": "Bearer"},
        )

    db = get_db()
    try:
        user = await db.users.find_one({"_id": object_id})
    except PyMongoError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable. Please ensure MongoDB is running and retry.",
        )

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )

    active_session_id = user.get("active_session_id")
    if not active_session_id or active_session_id != session_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please login again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.get("email_verified", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email not verified",
        )

    # Enforce server-side adult (18+) & pilot privacy consent gate
    if not (user.get("age_confirmed_18_plus") and user.get("pilot_consent")):
        req_path = request.url.path.rstrip("/")
        if req_path not in CONSENT_ALLOWLIST_PATHS:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Adult (18+) confirmation and pilot privacy consent are required before accessing this resource.",
            )

    # Remove sensitive fields & normalize RBAC/tenant fields
    user["id"] = str(user.pop("_id"))
    user.pop("password_hash", None)
    user.pop("active_session_id", None)
    user.setdefault("app_role", "learner")
    user.setdefault("cohort_id", "default-pilot")

    return user


def require_roles(*allowed_roles: str) -> Callable:
    """FastAPI dependency enforcing RBAC roles (returns 403 without invalidating session)."""
    allowed = {r.lower() for r in allowed_roles}

    async def _checker(user=Depends(get_current_user)):
        role = (user.get("app_role") or "learner").lower()
        if role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions for this resource.",
            )
        return user

    return _checker


require_instructor = require_roles("instructor", "admin")
require_admin = require_roles("admin")


def ensure_cohort_access(user: dict, target_cohort_id: str | None) -> str:
    """Enforce tenant/cohort isolation for instructors while allowing admins cross-cohort view."""
    role = (user.get("app_role") or "learner").lower()
    user_cohort = user.get("cohort_id") or "default-pilot"
    if role == "admin":
        return target_cohort_id or user_cohort
    if target_cohort_id and target_cohort_id != user_cohort:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: requested cohort is outside your assigned tenant.",
        )
    return user_cohort
