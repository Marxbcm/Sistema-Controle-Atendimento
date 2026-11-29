from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.core.config import get_settings


def get_tz() -> ZoneInfo:
    return ZoneInfo(get_settings().timezone)


def now_utc() -> datetime:
    """Agora em UTC, sem tzinfo (persistência em DATETIME)."""
    return datetime.now(UTC).replace(tzinfo=None)


def now_local() -> datetime:
    return datetime.now(get_tz())


def today_local() -> date:
    return now_local().date()


def to_local(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(get_tz())


def to_utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def parse_hhmm(value: str) -> time:
    hour, minute = value.strip().split(":")
    return time(int(hour), int(minute))


def is_within_expediente(inicio: str, fim: str, at: datetime | None = None) -> bool:
    local = at or now_local()
    if local.tzinfo is None:
        local = local.replace(tzinfo=get_tz())
    else:
        local = local.astimezone(get_tz())
    start = parse_hhmm(inicio)
    end = parse_hhmm(fim)
    current = local.time()
    if start <= end:
        return start <= current < end
    return current >= start or current < end


def local_day_utc_bounds(day: date) -> tuple[datetime, datetime]:
    tz = get_tz()
    start_local = datetime.combine(day, time.min, tzinfo=tz)
    end_local = start_local + timedelta(days=1)
    return to_utc_naive(start_local), to_utc_naive(end_local)


def local_month_bounds(year: int, month: int) -> tuple[date, date, datetime, datetime]:
    first = date(year, month, 1)
    if month == 12:
        next_first = date(year + 1, 1, 1)
    else:
        next_first = date(year, month + 1, 1)
    start_utc, _ = local_day_utc_bounds(first)
    end_utc, _ = local_day_utc_bounds(next_first)
    return first, next_first - timedelta(days=1), start_utc, end_utc


def iso_local(value: datetime | None) -> str | None:
    local = to_local(value)
    return local.isoformat() if local else None


def iso_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
