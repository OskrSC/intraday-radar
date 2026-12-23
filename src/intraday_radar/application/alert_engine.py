"""Deterministic rule-based alert engine for normalized market events.

This module generates informational alerts only; it has no order execution.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from typing import Callable

from intraday_radar.application.market_event import EventKind, FeedState, MarketEvent


class RuleType(StrEnum):
    PRICE_ABOVE = "PRICE_ABOVE"
    PRICE_BELOW = "PRICE_BELOW"
    SPREAD_ABOVE = "SPREAD_ABOVE"
    CHANGE_PERCENT_ABOVE = "CHANGE_PERCENT_ABOVE"
    CHANGE_PERCENT_BELOW = "CHANGE_PERCENT_BELOW"
    FEED_STATE = "FEED_STATE"


@dataclass(frozen=True, slots=True)
class AlertRule:
    rule_id: str
    instrument: str
    rule_type: RuleType
    threshold: float | str
    enabled: bool = True
    cooldown_seconds: float = 60.0

    def __post_init__(self) -> None:
        if not self.rule_id.strip() or not self.instrument.strip():
            raise ValueError("rule_id and instrument must be non-empty")
        if self.cooldown_seconds < 0:
            raise ValueError("cooldown_seconds must be >= 0")
        if self.rule_type != RuleType.FEED_STATE:
            try:
                numeric = float(self.threshold)
            except (TypeError, ValueError) as exc:
                raise ValueError("threshold must be numeric for this rule") from exc
            if not numeric == numeric or abs(numeric) == float("inf"):
                raise ValueError("threshold must be finite")


@dataclass(frozen=True, slots=True)
class Alert:
    alert_id: str
    rule_id: str
    instrument: str
    source: str
    rule_type: RuleType
    message: str
    observed_value: float | str
    threshold: float | str
    event_time_utc: datetime
    generated_time_utc: datetime
    event_id: str


class AlertEngine:
    """Evaluate event stream against rules, with per-rule cooldown deduplication."""

    def __init__(self, rules: list[AlertRule], *, clock: Callable[[], datetime] | None = None) -> None:
        ids = [rule.rule_id for rule in rules]
        if len(ids) != len(set(ids)):
            raise ValueError("rule_id values must be unique")
        self.rules = tuple(rules)
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._last_alert_at: dict[str, datetime] = {}
        self._previous_price: dict[str, float] = {}

    def evaluate(self, event: MarketEvent) -> list[Alert]:
        if event.kind not in (EventKind.QUOTE, EventKind.FEED_STATUS):
            return []
        payload = event.payload
        price_raw = payload.get("last", payload.get("price"))
        price = self._as_float(price_raw)
        spread = self._as_float(payload.get("spread_usd", payload.get("spread")))
        generated = self._clock()
        if generated.tzinfo is None or generated.utcoffset() is None:
            raise ValueError("clock must return timezone-aware datetime")
        alerts: list[Alert] = []

        for rule in self.rules:
            if not rule.enabled or rule.instrument != event.instrument:
                continue
            matched, observed, message = self._matches(rule, event, price, spread)
            if not matched:
                continue
            prior = self._last_alert_at.get(rule.rule_id)
            if prior is not None and (generated - prior).total_seconds() < rule.cooldown_seconds:
                continue
            self._last_alert_at[rule.rule_id] = generated
            alerts.append(Alert(
                alert_id=f"{event.event_id}:{rule.rule_id}", rule_id=rule.rule_id,
                instrument=event.instrument, source=event.source, rule_type=rule.rule_type,
                message=message, observed_value=observed, threshold=rule.threshold,
                event_time_utc=event.event_time_utc, generated_time_utc=generated,
                event_id=event.event_id,
            ))

        if price is not None and event.kind == EventKind.QUOTE:
            self._previous_price[event.instrument] = price
        return alerts

    def _matches(self, rule: AlertRule, event: MarketEvent, price: float | None,
                 spread: float | None) -> tuple[bool, float | str, str]:
        threshold = rule.threshold
        kind = rule.rule_type
        if kind in (RuleType.PRICE_ABOVE, RuleType.PRICE_BELOW):
            if price is None:
                return False, "", ""
            target = float(threshold)
            match = price > target if kind == RuleType.PRICE_ABOVE else price < target
            op = "above" if kind == RuleType.PRICE_ABOVE else "below"
            return match, price, f"{event.instrument} price {price:g} is {op} {target:g}"
        if kind == RuleType.SPREAD_ABOVE:
            if spread is None:
                return False, "", ""
            target = float(threshold)
            return spread > target, spread, f"{event.instrument} spread {spread:g} exceeds {target:g}"
        if kind in (RuleType.CHANGE_PERCENT_ABOVE, RuleType.CHANGE_PERCENT_BELOW):
            if price is None:
                return False, "", ""
            previous = self._previous_price.get(event.instrument)
            if previous is None or previous <= 0:
                return False, "", ""
            change = (price - previous) / previous * 100
            target = float(threshold)
            match = change > target if kind == RuleType.CHANGE_PERCENT_ABOVE else change < target
            op = "above" if kind == RuleType.CHANGE_PERCENT_ABOVE else "below"
            return match, change, f"{event.instrument} change {change:.3f}% is {op} {target:g}%"
        if kind == RuleType.FEED_STATE:
            state = str(event.payload.get("state", ""))
            target = str(threshold)
            return state.upper() == target.upper(), state, f"{event.source} feed state is {state}"
        return False, "", ""

    @staticmethod
    def _as_float(value: object) -> float | None:
        if value is None:
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if number != number or abs(number) == float("inf"):
            return None
        return number
