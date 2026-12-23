from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from intraday_radar.adapters.alert_repository import SQLiteAlertRepository
from intraday_radar.adapters.market_data_adapters import (
    KrakenBtcSpotAdapter,
    Mt5MarketDataAdapter,
)
from intraday_radar.application.alert_engine import (
    AlertEngine,
    AlertRule,
    RuleType,
)
from intraday_radar.application.market_event import (
    BoundedMarketEventQueue,
    EventKind,
)
from intraday_radar.application.market_pipeline import MarketEventPipeline


def build_eur_pipeline(tmp_path):
    """Pipeline aislado para validar alertas originadas en MT5."""
    queue = BoundedMarketEventQueue(maxsize=10)
    repository = SQLiteAlertRepository(tmp_path / "mt5_e2e.sqlite3")
    engine = AlertEngine([
        AlertRule(
            rule_id="e2e_eurusd_price_above",
            instrument="EURUSD",
            rule_type=RuleType.PRICE_ABOVE,
            threshold=1.05,
            cooldown_seconds=0,
        )
    ])
    return queue, repository, MarketEventPipeline(queue, engine, repository)


class FakeWebSocket:
    def __init__(self, adapter, message):
        self.adapter = adapter
        self.message = message
        self.sent = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def send(self, message):
        self.sent.append(json.loads(message))

    async def recv(self):
        # Detiene el adaptador después de entregar un ticker.
        self.adapter.stop()
        return json.dumps(self.message)


class FakeWebSocketConnect:
    def __init__(self, adapter, message):
        self.adapter = adapter
        self.message = message
        self.websocket = None

    def __call__(self, uri, **kwargs):
        self.websocket = FakeWebSocket(self.adapter, self.message)
        return self.websocket


@pytest.mark.e2e
def test_e2e_kraken_ticker_reaches_pipeline_and_sqlite(
    e2e_components, monkeypatch
):
    components = e2e_components
    adapter = KrakenBtcSpotAdapter(
        components["queue"],
        max_spread_usd=5,
        reconnect_delay_seconds=0,
    )

    message = {
        "channel": "ticker",
        "data": [{
            "symbol": "BTC/USD",
            "bid": "71000",
            "ask": "71001",
            "last": "71000.5",
            "timestamp": "2026-12-22T12:00:00Z",
        }],
    }

    connector = FakeWebSocketConnect(adapter, message)
    monkeypatch.setitem(
        sys.modules,
        "websockets",
        SimpleNamespace(connect=connector),
    )

    async def scenario():
        await adapter.run(duration_seconds=5)
        assert components["queue"].depth == 1
        alerts = await components["pipeline"].process_next()
        await components["queue"].join()
        return alerts

    alerts = asyncio.run(scenario())

    assert len(alerts) == 1
    assert alerts[0].rule_id == "e2e_btc_price_above_70000"
    assert alerts[0].source == "Kraken"
    assert alerts[0].instrument == "BTC/USD"

    stored = components["repository"].list_alerts()
    assert len(stored) == 1
    assert stored[0]["source"] == "Kraken"
    assert adapter.quotes_published == 1
    assert adapter.health.last_received_utc is not None

    subscription = connector.websocket.sent[0]
    assert subscription["params"]["channel"] == "ticker"
    assert subscription["params"]["symbol"] == ["BTC/USD"]


@pytest.mark.e2e
def test_e2e_kraken_rejects_excessive_spread(monkeypatch):
    queue = BoundedMarketEventQueue(maxsize=10)
    adapter = KrakenBtcSpotAdapter(
        queue,
        max_spread_usd=5,
        reconnect_delay_seconds=0,
    )

    message = {
        "channel": "ticker",
        "data": [{
            "symbol": "BTC/USD",
            "bid": "70000",
            "ask": "70010",
            "last": "70005",
            "timestamp": "2026-12-22T12:00:00Z",
        }],
    }

    connector = FakeWebSocketConnect(adapter, message)
    monkeypatch.setitem(
        sys.modules,
        "websockets",
        SimpleNamespace(connect=connector),
    )

    asyncio.run(adapter.run(duration_seconds=5))

    assert queue.depth == 0
    assert adapter.quotes_published == 0
    assert adapter.invalid_quotes == 1
    assert adapter.health.last_error.startswith("spread_exceeded_")


@pytest.mark.e2e
def test_e2e_mt5_tick_reaches_pipeline_and_sqlite(tmp_path):
    queue, repository, pipeline = build_eur_pipeline(tmp_path)

    class FakeMT5:
        def symbol_select(self, symbol, enable):
            return symbol == "EURUSD" and enable is True

        def symbol_info_tick(self, symbol):
            return SimpleNamespace(
                bid=1.10,
                ask=1.11,
                last=1.105,
                volume=10,
                time=1797931200,
                time_msc=1797931200000,
            )

        def last_error(self):
            return (0, "ok")

    adapter = Mt5MarketDataAdapter(
        queue,
        ["EURUSD"],
        mt5_module=FakeMT5(),
    )

    async def scenario():
        published = await adapter.poll_once()
        assert published == 1
        alerts = await pipeline.process_next()
        await queue.join()
        return alerts

    alerts = asyncio.run(scenario())

    assert len(alerts) == 1
    assert alerts[0].rule_id == "e2e_eurusd_price_above"
    assert alerts[0].source == "MT5"
    assert alerts[0].instrument == "EURUSD"

    stored = repository.list_alerts()
    assert len(stored) == 1
    assert stored[0]["source"] == "MT5"

    assert adapter.quotes_published == 1
    assert adapter.health.last_received_utc is not None


@pytest.mark.e2e
def test_e2e_mt5_uses_tick_time_when_time_msc_is_missing():
    queue = BoundedMarketEventQueue(maxsize=10)
    expected_timestamp = 1797931200

    class FakeMT5:
        def symbol_select(self, symbol, enable):
            return True

        def symbol_info_tick(self, symbol):
            return SimpleNamespace(
                bid=1.10,
                ask=1.11,
                last=1.105,
                volume=10,
                time=expected_timestamp,
            )

        def last_error(self):
            return (0, "ok")

    adapter = Mt5MarketDataAdapter(
        queue,
        ["EURUSD"],
        mt5_module=FakeMT5(),
    )

    async def scenario():
        assert await adapter.poll_once() == 1
        event = await queue.consume()
        queue.task_done()
        await queue.join()
        return event

    event = asyncio.run(scenario())

    expected = datetime.fromtimestamp(
        expected_timestamp,
        tz=timezone.utc,
    )

    assert event.event_time_utc == expected
    assert event.event_time_utc.tzinfo == timezone.utc
    assert event.source == "MT5"


@pytest.mark.e2e
def test_e2e_mt5_rejects_invalid_tick_without_publishing():
    queue = BoundedMarketEventQueue(maxsize=10)

    class FakeMT5:
        def symbol_select(self, symbol, enable):
            return True

        def symbol_info_tick(self, symbol):
            return SimpleNamespace(
                bid=0,
                ask=1.11,
                last=1.0,
                volume=1,
                time=1797931200,
                time_msc=1797931200000,
            )

        def last_error(self):
            return (0, "ok")

    adapter = Mt5MarketDataAdapter(
        queue,
        ["EURUSD"],
        mt5_module=FakeMT5(),
    )

    published = asyncio.run(adapter.poll_once())

    assert published == 0
    assert queue.depth == 0
    assert adapter.quotes_published == 0
    assert adapter.errors == 1
