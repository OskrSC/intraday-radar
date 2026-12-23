import asyncio
from datetime import datetime, timedelta, timezone

from intraday_radar.application.market_event import (
    BoundedMarketEventQueue,
    EventKind,
    FeedHealth,
    FeedState,
    MarketEvent,
)


def event(n: int) -> MarketEvent:
    now = datetime.now(timezone.utc)
    return MarketEvent(
        event_id=f"evt-{n}",
        kind=EventKind.QUOTE,
        source="Kraken",
        instrument="BTC/USD",
        event_time_utc=now - timedelta(milliseconds=20),
        received_time_utc=now,
        payload={"bid": 100.0, "ask": 100.1},
    )


def test_market_event_latency_and_timezone_validation():
    e = event(1)
    assert e.latency_ms >= 19
    assert e.to_dict()["kind"] == "QUOTE"


def test_market_event_rejects_naive_datetime():
    now = datetime.now()
    try:
        MarketEvent("x", EventKind.QUOTE, "Kraken", "BTC/USD", now, now)
    except ValueError as exc:
        assert "timezone-aware" in str(exc)
    else:
        raise AssertionError("Expected ValueError")


def test_queue_drop_oldest_policy():
    async def run():
        q = BoundedMarketEventQueue(maxsize=2, drop_oldest=True)
        await q.publish(event(1))
        await q.publish(event(2))
        await q.publish(event(3))
        assert q.depth == 2
        assert q.dropped == 1
        first = await q.consume()
        assert first.event_id == "evt-2"
        q.task_done()
        second = await q.consume()
        assert second.event_id == "evt-3"
        q.task_done()
        await q.join()
    asyncio.run(run())


def test_queue_reject_new_policy():
    async def run():
        q = BoundedMarketEventQueue(maxsize=1, drop_oldest=False)
        assert await q.publish(event(1))
        assert not await q.publish(event(2))
        assert q.dropped == 1
        item = await q.consume()
        assert item.event_id == "evt-1"
        q.task_done()
        await q.join()
    asyncio.run(run())


def test_feed_health_degrades_when_stale():
    health = FeedHealth("Kraken", stale_after_seconds=10)
    health.mark_connected()
    health.mark_quote_received()
    baseline = health.last_received_monotonic
    assert health.evaluate(now_monotonic=baseline + 5) == FeedState.CONNECTED
    assert health.evaluate(now_monotonic=baseline + 11) == FeedState.DEGRADED
    assert health.last_error.startswith("stale_quote_age_")
