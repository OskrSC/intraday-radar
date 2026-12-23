from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from intraday_radar.adapters.alert_repository import SQLiteAlertRepository
from intraday_radar.application.alert_engine import AlertEngine, AlertRule, RuleType
from intraday_radar.application.market_event import BoundedMarketEventQueue, EventKind, MarketEvent
from intraday_radar.application.market_pipeline import MarketEventPipeline


def quote(event_id: str, last: float) -> MarketEvent:
    now = datetime.now(timezone.utc)
    return MarketEvent(
        event_id=event_id, kind=EventKind.QUOTE, source="TestFeed", instrument="BTC/USD",
        event_time_utc=now, received_time_utc=now,
        payload={"last": last, "spread_usd": 1.0},
    )


def make_pipeline(tmp_path):
    queue = BoundedMarketEventQueue(maxsize=10)
    engine = AlertEngine([AlertRule("btc-high", "BTC/USD", RuleType.PRICE_ABOVE, 50000, cooldown_seconds=0)])
    repository = SQLiteAlertRepository(tmp_path / "alerts.sqlite")
    return queue, repository, MarketEventPipeline(queue, engine, repository)


def test_process_event_evaluates_and_persists_alert(tmp_path):
    _, repository, pipeline = make_pipeline(tmp_path)
    alerts = asyncio.run(pipeline.process_event(quote("evt-1", 51000)))
    assert len(alerts) == 1
    assert repository.count(instrument="BTC/USD") == 1
    assert pipeline.metrics.events_processed == 1
    assert pipeline.metrics.alerts_generated == 1
    assert pipeline.metrics.alerts_persisted == 1


def test_queue_consume_process_and_task_done(tmp_path):
    queue, repository, pipeline = make_pipeline(tmp_path)

    async def scenario():
        await queue.publish(quote("evt-2", 52000))
        await pipeline.process_next()
        await queue.join()

    asyncio.run(scenario())
    assert repository.count() == 1
    assert queue.depth == 0


def test_no_alert_persists_when_threshold_not_met(tmp_path):
    _, repository, pipeline = make_pipeline(tmp_path)
    alerts = asyncio.run(pipeline.process_event(quote("evt-3", 49000)))
    assert alerts == []
    assert repository.count() == 0
    assert pipeline.metrics.events_processed == 1


def test_persistence_duplicate_counted(tmp_path):
    _, repository, pipeline = make_pipeline(tmp_path)
    event = quote("evt-4", 51000)
    first = asyncio.run(pipeline.process_event(event))
    # Reset engine cooldown to simulate reprocessing same event in the app layer.
    pipeline.engine._last_alert_at.clear()
    second = asyncio.run(pipeline.process_event(event))
    assert len(first) == len(second) == 1
    assert repository.count() == 1
    assert pipeline.metrics.alerts_persisted == 1
    assert pipeline.metrics.persistence_duplicates == 1


def test_processing_failure_counted_and_contained(tmp_path):
    _, _, pipeline = make_pipeline(tmp_path)

    class BrokenEngine:
        def evaluate(self, event):
            raise RuntimeError("test failure")

    pipeline.engine = BrokenEngine()  # type: ignore[assignment]
    result = asyncio.run(pipeline.process_event(quote("evt-5", 51000)))
    assert result == []
    assert pipeline.metrics.processing_errors == 1
