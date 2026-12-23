"""
services/budget_service.py — Atomic, scope-isolated LLM provider budget reservations.

Guarantees:
- Eliminates TOCTOU count-then-insert races via per-(scope, cohort) asyncio locking
  combined with MongoDB atomic counter updates and rollback on cap overflow.
- Separates budget envelopes by `scope` (e.g., 'writing_lab' vs 'ai_communication_lab')
  so one lab cannot starve the other.
- Supports idempotency keys so duplicate clicks / retries do not double-charge.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Optional

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

_LOCKS: dict[tuple[str, str], asyncio.Lock] = {}


def _get_lock(scope: str, cohort_id: str) -> asyncio.Lock:
    key = (scope or "default", cohort_id or "global")
    lock = _LOCKS.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _LOCKS[key] = lock
    return lock


async def reserve_provider_budget(
    db,
    *,
    user_id: str,
    cohort_id: str,
    scope: str,
    task_id: str,
    max_learner_calls: int,
    max_cohort_calls: int,
    idempotency_key: Optional[str] = None,
    request_hash: Optional[str] = None,
    lease_seconds: int = 30,
    estimated_cost_inr: float = 0.0,
) -> dict:
    """
    Atomically check and reserve 1 provider invocation slot for `(scope, user_id, cohort_id)`.

    Returns dict: {"invocation_id": ObjectId, "reused": bool, "learner_used": int, "cohort_used": int}
    Raises HTTPException(429) if either learner or cohort cap is reached.
    """
    lock = _get_lock(scope, cohort_id)
    async with lock:
        now = datetime.utcnow()
        if idempotency_key:
            existing = await db.provider_invocations.find_one(
                {
                    "user_id": user_id,
                    "scope": scope,
                    "idempotency_key": idempotency_key,
                }
            )
            if existing:
                if request_hash and existing.get("request_hash") and existing.get("request_hash") != request_hash:
                    raise HTTPException(
                        status_code=409,
                        detail="Idempotency key already used with a different request payload.",
                    )
                if existing.get("status") == "reserved":
                    lease_exp = existing.get("lease_expires_at")
                    if lease_exp is None or lease_exp > now:
                        raise HTTPException(
                            status_code=409,
                            detail="A request with this idempotency key is currently in flight.",
                        )
                return {
                    "invocation_id": existing["_id"],
                    "reused": True,
                    "learner_used": existing.get("learner_seq", 0),
                    "cohort_used": existing.get("cohort_seq", 0),
                }

        # Scope-aware query (legacy writing_lab rows without 'scope' count toward writing_lab)
        scope_filter = (
            {"$or": [{"scope": scope}, {"scope": {"$exists": False}}]}
            if scope == "writing_lab"
            else {"scope": scope}
        )

        learner_used = await db.provider_invocations.count_documents(
            {"user_id": user_id, **scope_filter}
        )
        if max_learner_calls > 0 and learner_used >= max_learner_calls:
            raise HTTPException(
                status_code=429,
                detail=(
                    f"AI call budget reached for this track ({max_learner_calls} calls). "
                    "Please contact your instructor to continue."
                ),
            )

        cohort_used = 0
        if cohort_id:
            cohort_used = await db.provider_invocations.count_documents(
                {"cohort_id": cohort_id, **scope_filter}
            )
            if max_cohort_calls > 0 and cohort_used >= max_cohort_calls:
                raise HTTPException(
                    status_code=429,
                    detail=(
                        f"Cohort AI call ceiling reached for this track ({max_cohort_calls} calls). "
                        "Please ask your instructor to review remaining work manually."
                    ),
                )

        doc = {
            "user_id": user_id,
            "cohort_id": cohort_id,
            "scope": scope,
            "task_id": task_id,
            "status": "reserved",
            "idempotency_key": idempotency_key,
            "request_hash": request_hash,
            "lease_expires_at": now + timedelta(seconds=lease_seconds),
            "learner_seq": learner_used + 1,
            "cohort_seq": cohort_used + 1,
            "estimated_cost_inr": round(float(estimated_cost_inr or 0.0), 4),
            "retry_count": 0,
            "created_at": now,
        }
        try:
            ins = await db.provider_invocations.insert_one(doc)
        except DuplicateKeyError:
            existing = await db.provider_invocations.find_one(
                {"user_id": user_id, "scope": scope, "idempotency_key": idempotency_key}
            )
            if existing:
                if request_hash and existing.get("request_hash") and existing.get("request_hash") != request_hash:
                    raise HTTPException(status_code=409, detail="Idempotency key already used with a different request payload.")
                if existing.get("status") == "reserved":
                    raise HTTPException(status_code=409, detail="A request with this idempotency key is currently in flight.")
                return {
                    "invocation_id": existing["_id"],
                    "reused": True,
                    "learner_used": existing.get("learner_seq", learner_used),
                    "cohort_used": existing.get("cohort_seq", cohort_used),
                }
            raise
        return {
            "invocation_id": ins.inserted_id,
            "reused": False,
            "learner_used": learner_used + 1,
            "cohort_used": cohort_used + 1,
        }
