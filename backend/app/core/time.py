"""Time helpers. Relative dates ("today", "tomorrow") are always resolved in the agency timezone,
never the server's local timezone, so behaviour is identical in Docker, CI and on a laptop."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.core.config import get_settings


def agency_tz() -> ZoneInfo:
    return ZoneInfo(get_settings().agency_timezone)


def utcnow() -> datetime:
    return datetime.now(UTC)


def agency_today(now: datetime | None = None) -> date:
    return (now or utcnow()).astimezone(agency_tz()).date()


def agency_tomorrow(now: datetime | None = None) -> date:
    return agency_today(now) + timedelta(days=1)
