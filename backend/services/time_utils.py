"""
services/time_utils.py — Unified Cohort Reporting Timezone Helpers

Ensures daily_stats writes (analytics_service.py) and dashboard/analytics reads
(routes/analytics.py) ALWAYS agree on "today" and day boundaries, including across
the India midnight boundary (00:00–05:30 IST).
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None  # type: ignore

from config import REPORTING_TIMEZONE


def get_reporting_tz():
    """Return the configured reporting ZoneInfo (default: Asia/Kolkata)."""
    tz_name = (os.getenv("REPORTING_TIMEZONE") or REPORTING_TIMEZONE or "Asia/Kolkata").strip()
    if ZoneInfo is not None:
        try:
            return ZoneInfo(tz_name)
        except Exception:
            pass
    # Fallback to fixed IST (+05:30) if Asia/Kolkata was requested without tzdata
    if tz_name.lower() in {"asia/kolkata", "asia/calcutta", "ist"}:
        return timezone(timedelta(hours=5, minutes=30))
    return timezone.utc


def reporting_now(utc_dt: Optional[datetime] = None) -> datetime:
    """Return timezone-aware current time in the configured reporting timezone."""
    if utc_dt is None:
        base_utc = datetime.now(timezone.utc)
    elif utc_dt.tzinfo is None:
        base_utc = utc_dt.replace(tzinfo=timezone.utc)
    else:
        base_utc = utc_dt.astimezone(timezone.utc)
    return base_utc.astimezone(get_reporting_tz())


def reporting_today_str(utc_dt: Optional[datetime] = None) -> str:
    """Return YYYY-MM-DD for 'today' in the configured reporting timezone."""
    return reporting_now(utc_dt).date().isoformat()


def reporting_date_str(dt: Optional[datetime]) -> str:
    """Convert a UTC (naive or aware) datetime into a reporting-timezone YYYY-MM-DD string."""
    if dt is None:
        return reporting_today_str()
    return reporting_now(dt).date().isoformat()


def reporting_day_bounds_utc(
    target_date: Optional[str] = None,
    utc_now: Optional[datetime] = None,
) -> Tuple[datetime, datetime]:
    """
    Return (start_utc_naive, end_utc_naive) covering the full reporting-timezone calendar day.
    Returned datetimes are naive UTC to match MongoDB datetime.utcnow() fields.
    """
    tz = get_reporting_tz()
    if target_date:
        y, m, d = [int(p) for p in target_date.split("-")]
        local_start = datetime(y, m, d, 0, 0, 0, tzinfo=tz)
    else:
        now_local = reporting_now(utc_now)
        local_start = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    local_end = local_start + timedelta(days=1)
    start_utc = local_start.astimezone(timezone.utc).replace(tzinfo=None)
    end_utc = local_end.astimezone(timezone.utc).replace(tzinfo=None)
    return start_utc, end_utc
