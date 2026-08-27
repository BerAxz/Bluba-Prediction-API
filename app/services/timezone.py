"""Timezone policy for BLUBA.

Database timestamps are stored as naive UTC values for compatibility with the
existing PostgreSQL schema.  Values crossing the API boundary are timezone
aware UTC values.  Calendar filters are interpreted in the configured
application timezone so that "Hoy" and "Ayer" match the caregiver's clock.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.core.config import settings


def application_zone() -> ZoneInfo:
    try:
        return ZoneInfo(settings.application_timezone)
    except Exception:  # pragma: no cover - invalid deployment configuration
        return ZoneInfo("UTC")


def as_utc(value: datetime | None) -> datetime | None:
    """Return an aware UTC datetime for a value read from the database."""

    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def to_utc_naive(value: datetime, *, naive_timezone: ZoneInfo | None = None) -> datetime:
    """Convert an API/import datetime to the database's naive UTC format.

    Naive input is treated as a wall-clock value in the configured application
    timezone.  Explicit offsets always win, which makes CSV and frontend input
    deterministic around midnight and daylight-saving transitions.
    """

    zone = naive_timezone or application_zone()
    aware = value.replace(tzinfo=zone) if value.tzinfo is None else value
    return aware.astimezone(UTC).replace(tzinfo=None)


def local_date(value: datetime) -> date:
    """Return the configured local calendar date of a stored/API datetime."""

    aware = as_utc(value)
    assert aware is not None
    return aware.astimezone(application_zone()).date()


def local_day_bounds(day: date) -> tuple[datetime, datetime]:
    """Return [local midnight, next local midnight) as naive UTC values."""

    zone = application_zone()
    start = datetime.combine(day, time.min, tzinfo=zone)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=zone)
    return to_utc_naive(start), to_utc_naive(end)


def cutoff_date(value: date | datetime) -> date:
    """Resolve a cutoff's local calendar date."""

    return value if isinstance(value, date) and not isinstance(value, datetime) else local_date(value)


def cutoff_datetime(value: date | datetime) -> datetime:
    """Resolve a cutoff to an inclusive UTC-naive timestamp.

    Datetime values inside the domain are already UTC-naive because they came
    from the database.  API-boundary datetimes must be normalized with
    :func:`to_utc_naive` before entering this helper.
    """

    if isinstance(value, datetime):
        return to_utc_naive(value) if value.tzinfo else value
    return local_day_bounds(value)[1].replace(microsecond=0) - timedelta(microseconds=1)


def local_midnight_utc(day: date) -> datetime:
    """Represent a local calendar date's midnight as an aware UTC value."""

    return as_utc(datetime.combine(day, time.min, tzinfo=application_zone()))  # type: ignore[return-value]
