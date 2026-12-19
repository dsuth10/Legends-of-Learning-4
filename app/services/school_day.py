"""School-day boundary helpers (spec 006).

Datetimes in this app are naive UTC. The school day ends at local midnight in
``SCHOOL_TIMEZONE`` (default Australia/Brisbane), returned as naive UTC.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

DEFAULT_SCHOOL_TIMEZONE = "Australia/Brisbane"


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def school_tz() -> ZoneInfo:
    """Return the configured school timezone, falling back to the default."""
    name = DEFAULT_SCHOOL_TIMEZONE
    try:
        from flask import current_app, has_app_context

        if has_app_context():
            name = current_app.config.get("SCHOOL_TIMEZONE") or DEFAULT_SCHOOL_TIMEZONE
    except Exception:  # pragma: no cover - flask always present in app
        pass
    try:
        return ZoneInfo(name)
    except Exception:
        return ZoneInfo(DEFAULT_SCHOOL_TIMEZONE)


def end_of_school_day(now_utc: Optional[datetime] = None) -> datetime:
    """Next local midnight after ``now_utc`` (naive UTC in, naive UTC out)."""
    now_utc = now_utc or _utc_now_naive()
    tz = school_tz()
    local = now_utc.replace(tzinfo=timezone.utc).astimezone(tz)
    next_midnight = datetime.combine(local.date() + timedelta(days=1), datetime.min.time())
    return next_midnight.replace(tzinfo=tz).astimezone(timezone.utc).replace(tzinfo=None)


def start_of_school_day(now_utc: Optional[datetime] = None) -> datetime:
    """Most recent local midnight at or before ``now_utc`` (naive UTC)."""
    now_utc = now_utc or _utc_now_naive()
    tz = school_tz()
    local = now_utc.replace(tzinfo=timezone.utc).astimezone(tz)
    midnight = datetime.combine(local.date(), datetime.min.time())
    return midnight.replace(tzinfo=tz).astimezone(timezone.utc).replace(tzinfo=None)


def to_school_local(dt_utc: Optional[datetime]) -> Optional[datetime]:
    """Convert naive UTC to naive school-local time for display."""
    if dt_utc is None:
        return None
    return dt_utc.replace(tzinfo=timezone.utc).astimezone(school_tz()).replace(tzinfo=None)
