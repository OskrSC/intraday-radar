"""Async orchestration for event -> rules -> persistent informational alerts."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Protocol

from intraday_radar.application.alert_engine import Alert, AlertEngine
from intraday_radar.application.market_event import BoundedMarketEventQueue, MarketEvent

LOG = logging.getLogger("intraday_radar.pipeline")


class AlertRepository(Protocol):
    def save_many(self, alerts: list[Alert]) -> int: ...


@dataclass(slots=True)
class PipelineMetrics:
    events_processed: int = 0
    alerts_generated: int = 0
    alerts_persisted: int = 0
    persistence_duplicates: int = 0
    processing_errors: int = 0


class MarketEventPipeline:
    """Consumes queued market events, evaluates rules, and persists alerts.

    This service deliberately has no trading/order execution capability.
    """

    def __init__(
        self,
        queue: BoundedMarketEventQueue,
        engine: AlertEngine,
        repository: AlertRepository,
    ) -> None:
        self.queue = queue
        self.engine = engine
        self.repository = repository
        self.metrics = PipelineMetrics()
        self.running = False

    async def process_next(self) -> list[Alert]:
        """Consume and process one event; errors are logged and counted."""
        event = await self.queue.consume()
        try:
            return await self.process_event(event)
        finally:
            self.queue.task_done()

    async def process_event(self, event: MarketEvent) -> list[Alert]:
        """Process an event without queue handling (useful for tests/replay)."""
        self.metrics.events_processed += 1
        try:
            alerts = self.engine.evaluate(event)
            self.metrics.alerts_generated += len(alerts)
            if alerts:
                persisted = await asyncio.to_thread(self.repository.save_many, alerts)
                self.metrics.alerts_persisted += persisted
                self.metrics.persistence_duplicates += len(alerts) - persisted
            return alerts
        except Exception:
            self.metrics.processing_errors += 1
            LOG.exception(
                "Market event processing failed event_id=%s instrument=%s source=%s",
                event.event_id, event.instrument, event.source,
            )
            return []

    async def run(self) -> None:
        """Run the queue consumer until stop() is called or task is cancelled."""
        self.running = True
        try:
            while self.running:
                await self.process_next()
        except asyncio.CancelledError:
            raise
        finally:
            self.running = False

    def stop(self) -> None:
        """Request shutdown; run() exits after the currently awaited event."""
        self.running = False
