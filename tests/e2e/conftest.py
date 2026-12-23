from __future__ import annotations

from datetime import datetime, timezone

import pytest

from intraday_radar.adapters.alert_repository import SQLiteAlertRepository
from intraday_radar.application.alert_engine import (
    AlertEngine,
    AlertRule,
    RuleType,
)
from intraday_radar.application.market_event import (
    BoundedMarketEventQueue,
    EventKind,
    MarketEvent,
)
from intraday_radar.application.market_pipeline import MarketEventPipeline


@pytest.fixture
def e2e_event_factory():
    """Build deterministic market events for E2E tests."""

    def build(
        event_id: str = "e2e-btc-001",
        last: float = 71000.0,
        spread_usd: float = 1.0,
    ) -> MarketEvent:
        now = datetime.now(timezone.utc)

        return MarketEvent(
            event_id=event_id,
            kind=EventKind.QUOTE,
            source="E2E_SIMULATION",
            instrument="BTC/USD",
            event_time_utc=now,
            received_time_utc=now,
            payload={
                "last": last,
                "spread_usd": spread_usd,
            },
        )

    return build


@pytest.fixture
def e2e_components(tmp_path):
    """Create an isolated pipeline and SQLite database."""

    database_path = tmp_path / "e2e_alerts.sqlite3"

    queue = BoundedMarketEventQueue(maxsize=20)

    rules = [
        AlertRule(
            rule_id="e2e_btc_price_above_70000",
            instrument="BTC/USD",
            rule_type=RuleType.PRICE_ABOVE,
            threshold=70000,
            enabled=True,
            cooldown_seconds=0,
        ),
        AlertRule(
            rule_id="e2e_btc_spread_above_3",
            instrument="BTC/USD",
            rule_type=RuleType.SPREAD_ABOVE,
            threshold=3,
            enabled=True,
            cooldown_seconds=0,
        ),
    ]

    engine = AlertEngine(rules)
    repository = SQLiteAlertRepository(database_path)

    pipeline = MarketEventPipeline(
        queue=queue,
        engine=engine,
        repository=repository,
    )

    return {
        "database_path": database_path,
        "queue": queue,
        "engine": engine,
        "repository": repository,
        "pipeline": pipeline,
    }
