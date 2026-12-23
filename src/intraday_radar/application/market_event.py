"""Canonical market-event model and bounded async event queue.

Data-only infrastructure for intraday_radar. This module never submits orders.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Mapping


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class EventKind(StrEnum):
    QUOTE = "QUOTE"
    NEWS = "NEWS"
    ECONOMIC_RELEASE = "ECONOMIC_RELEASE"
    FEED_STATUS = "FEED_STATUS"
    ALERT = "ALERT"


class FeedState(StrEnum):
    CONNECTED = "CONNECTED"
    DEGRADED = "DEGRADED"
    DISCONNECTED = "DISCONNECTED"
    RECOVERING = "RECOVERING"


@dataclass(frozen=True, slots=True)
class MarketEvent:
    event_id: str
    kind: EventKind
    source: str
    instrument: str
    event_time_utc: datetime
    received_time_utc: datetime
    payload: Mapping[str, Any] = field(default_factory=dict)
    correlation_id: str | None = None

    def __post_init__(self) -> None:
        if not self.event_id.strip():
            raise ValueError("event_id must be non-empty")
        if not self.source.strip():
            raise ValueError("source must be non-empty")
        if not self.instrument.strip():
            raise ValueError("instrument must be non-empty")
        if self.event_time_utc.tzinfo is None or self.event_time_utc.utcoffset() is None:
            raise ValueError("event_time_utc must be timezone-aware")
        if self.received_time_utc.tzinfo is None or self.received_time_utc.utcoffset() is None:
            raise ValueError("received_time_utc must be timezone-aware")

    @property
    def latency_ms(self) -> float:
        return max(
            0.0,
            (self.received_time_utc - self.event_time_utc).total_seconds() * 1000,
        )

    @property
    def age_seconds(self) -> float:
        return max(0.0, (utc_now() - self.received_time_utc).total_seconds())

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "kind": self.kind.value,
            "source": self.source,
            "instrument": self.instrument,
            "event_time_utc": self.event_time_utc.isoformat(),
            "received_time_utc": self.received_time_utc.isoformat(),
            "latency_ms": round(self.latency_ms, 3),
            "payload": dict(self.payload),
            "correlation_id": self.correlation_id,
        }


class BoundedMarketEventQueue:
    """Async FIFO with explicit overflow behavior and counters."""

    def __init__(self, maxsize: int = 1000, drop_oldest: bool = True) -> None:
        if maxsize < 1:
            raise ValueError("maxsize must be >= 1")
        self._queue: asyncio.Queue[MarketEvent] = asyncio.Queue(maxsize=maxsize)
        self.drop_oldest = drop_oldest
        self.accepted = 0
        self.dropped = 0

    async def publish(self, event: MarketEvent) -> bool:
        if not self._queue.full():
            self._queue.put_nowait(event)
            self.accepted += 1
            return True
        if not self.drop_oldest:
            self.dropped += 1
            return False
        try:
            self._queue.get_nowait()
            self._queue.task_done()
        except asyncio.QueueEmpty:
            pass
        self._queue.put_nowait(event)
        self.accepted += 1
        self.dropped += 1
        return True

    async def consume(self) -> MarketEvent:
        return await self._queue.get()

    def task_done(self) -> None:
        self._queue.task_done()

    async def join(self) -> None:
        await self._queue.join()

    @property
    def depth(self) -> int:
        return self._queue.qsize()


@dataclass(slots=True)
class FeedHealth:
    source: str
    stale_after_seconds: float = 15.0
    state: FeedState = FeedState.DISCONNECTED
    last_received_monotonic: float | None = None
    last_received_utc: datetime | None = None
    last_error: str | None = None

    def mark_connected(self) -> None:
        self.state = FeedState.CONNECTED
        self.last_error = None

    def mark_quote_received(self, received_utc: datetime | None = None) -> None:
        self.last_received_monotonic = time.monotonic()
        self.last_received_utc = received_utc or utc_now()
        self.state = FeedState.CONNECTED
        self.last_error = None

    def mark_error(self, error: str) -> None:
        self.last_error = error
        self.state = FeedState.DEGRADED

    def mark_disconnected(self, error: str | None = None) -> None:
        self.state = FeedState.DISCONNECTED
        self.last_error = error

    def evaluate(self, now_monotonic: float | None = None) -> FeedState:
        if self.last_received_monotonic is None:
            if self.state == FeedState.CONNECTED:
                self.state = FeedState.DEGRADED
            return self.state
        now = now_monotonic if now_monotonic is not None else time.monotonic()
        age = now - self.last_received_monotonic
        if age > self.stale_after_seconds and self.state == FeedState.CONNECTED:
            self.state = FeedState.DEGRADED
            self.last_error = f"stale_quote_age_{age:.3f}s"
        return self.state
