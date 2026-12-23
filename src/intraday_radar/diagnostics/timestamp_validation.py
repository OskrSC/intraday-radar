from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class TimestampResult:
    timestamp_utc: str | None
    age_seconds: float | None
    valid: bool
    future: bool
    stale: bool
    reason: str


def validate_timestamp(
    timestamp: datetime | None,
    *,
    now: datetime | None = None,
    max_age_seconds: float = 15.0,
    future_tolerance_seconds: float = 2.0,
) -> TimestampResult:
    if timestamp is None:
        return TimestampResult(
            None, None, False, False, False, "missing_timestamp"
        )

    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        return TimestampResult(
            None, None, False, False, False, "naive_timestamp"
        )

    if max_age_seconds < 0 or future_tolerance_seconds < 0:
        raise ValueError("Timestamp tolerances must be non-negative.")

    current = now or datetime.now(timezone.utc)

    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("now must be timezone-aware.")

    stamp_utc = timestamp.astimezone(timezone.utc)
    now_utc = current.astimezone(timezone.utc)
    age = (now_utc - stamp_utc).total_seconds()

    future = age < -future_tolerance_seconds
    stale = age > max_age_seconds

    if future:
        reason = "future_timestamp"
    elif stale:
        reason = "stale_timestamp"
    else:
        reason = "valid"

    return TimestampResult(
        timestamp_utc=stamp_utc.isoformat(),
        age_seconds=round(age, 3),
        valid=not future and not stale,
        future=future,
        stale=stale,
        reason=reason,
    )
