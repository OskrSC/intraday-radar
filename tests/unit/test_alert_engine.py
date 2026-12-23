from datetime import datetime, timedelta, timezone

import pytest

from intraday_radar.application.alert_engine import AlertEngine, AlertRule, RuleType
from intraday_radar.application.market_event import EventKind, MarketEvent

BASE = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def event(event_id: str, payload: dict, kind: EventKind = EventKind.QUOTE, instrument: str = "BTC/USD") -> MarketEvent:
    return MarketEvent(event_id, kind, "Kraken", instrument, BASE, BASE, payload)


def test_price_above_alert_and_cooldown():
    clock_time = [BASE]
    rule = AlertRule("r1", "BTC/USD", RuleType.PRICE_ABOVE, 100)
    engine = AlertEngine([rule], clock=lambda: clock_time[0])
    assert len(engine.evaluate(event("e1", {"last": 101}))) == 1
    assert engine.evaluate(event("e2", {"last": 102})) == []
    clock_time[0] += timedelta(seconds=61)
    assert len(engine.evaluate(event("e3", {"last": 103}))) == 1


def test_spread_rule_and_instrument_filter():
    rules = [AlertRule("spread", "BTC/USD", RuleType.SPREAD_ABOVE, 2)]
    engine = AlertEngine(rules, clock=lambda: BASE)
    assert len(engine.evaluate(event("e1", {"spread_usd": 3}))) == 1
    assert engine.evaluate(event("e2", {"spread_usd": 3}, instrument="ETH/USD")) == []


def test_percent_change_rule_requires_baseline():
    rule = AlertRule("pct", "BTC/USD", RuleType.CHANGE_PERCENT_ABOVE, 1)
    engine = AlertEngine([rule], clock=lambda: BASE)
    assert engine.evaluate(event("e1", {"last": 100})) == []
    result = engine.evaluate(event("e2", {"last": 102}))
    assert len(result) == 1
    assert result[0].observed_value == pytest.approx(2.0)


def test_feed_state_rule():
    rule = AlertRule("feed", "BTC/USD", RuleType.FEED_STATE, "DEGRADED")
    engine = AlertEngine([rule], clock=lambda: BASE)
    result = engine.evaluate(event("e1", {"state": "DEGRADED"}, EventKind.FEED_STATUS))
    assert len(result) == 1


def test_validation_unique_ids_and_cooldown():
    with pytest.raises(ValueError):
        AlertRule("", "BTC/USD", RuleType.PRICE_ABOVE, 1)
    rule = AlertRule("r", "BTC/USD", RuleType.PRICE_ABOVE, 1)
    with pytest.raises(ValueError):
        AlertEngine([rule, rule])
    with pytest.raises(ValueError):
        AlertRule("r", "BTC/USD", RuleType.PRICE_ABOVE, 1, cooldown_seconds=-1)
