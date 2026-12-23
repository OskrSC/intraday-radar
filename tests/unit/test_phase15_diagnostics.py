from datetime import datetime, timedelta, timezone

import pytest

from intraday_radar.diagnostics import (
    summarize_latency,
    validate_timestamp,
)


def test_valid_timestamp():
    now = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
    stamp = now - timedelta(seconds=5)

    result = validate_timestamp(stamp, now=now, max_age_seconds=15)

    assert result.valid
    assert not result.stale
    assert not result.future
    assert result.age_seconds == 5


def test_stale_timestamp():
    now = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
    stamp = now - timedelta(seconds=30)

    result = validate_timestamp(stamp, now=now, max_age_seconds=15)

    assert not result.valid
    assert result.stale
    assert result.reason == "stale_timestamp"


def test_future_timestamp():
    now = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
    stamp = now + timedelta(seconds=10)

    result = validate_timestamp(stamp, now=now)

    assert not result.valid
    assert result.future
    assert result.reason == "future_timestamp"


def test_naive_timestamp_is_rejected():
    stamp = datetime(2026, 12, 23, 12, 0)

    result = validate_timestamp(stamp)

    assert not result.valid
    assert result.reason == "naive_timestamp"


def test_missing_timestamp_is_rejected():
    result = validate_timestamp(None)

    assert not result.valid
    assert result.reason == "missing_timestamp"


def test_timestamp_with_timezone_offset_is_normalized():
    stamp = datetime.fromisoformat("2026-12-23T14:00:00+02:00")
    now = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)

    result = validate_timestamp(stamp, now=now)

    assert result.valid
    assert result.age_seconds == 0
    assert result.timestamp_utc == "2026-12-23T12:00:00+00:00"


def test_latency_summary():
    result = summarize_latency([10, 20, 30, 40, 50])

    assert result.samples == 5
    assert result.minimum_ms == 10
    assert result.average_ms == 30
    assert result.median_ms == 30
    assert result.maximum_ms == 50


def test_empty_latency_summary():
    result = summarize_latency([])

    assert result.samples == 0
    assert result.average_ms is None


def test_negative_latency_is_rejected():
    with pytest.raises(ValueError):
        summarize_latency([10, -1])


def test_negative_timestamp_tolerance_is_rejected():
    now = datetime.now(timezone.utc)

    with pytest.raises(ValueError):
        validate_timestamp(now, max_age_seconds=-1)
