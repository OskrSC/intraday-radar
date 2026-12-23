"""Lifecycle supervision and health snapshots for market-data feeds."""
from __future__ import annotations

import asyncio
import logging
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from dataclasses import asdict, dataclass
from typing import Any

from intraday_radar.application.market_event import FeedHealth, FeedState

LOG = logging.getLogger("intraday_radar.feed_supervisor")


@dataclass(frozen=True, slots=True)
class FeedHealthSnapshot:
    source: str
    state: str
    last_error: str | None
    quotes_published: int
    errors: int
    quote_age_seconds: float | None = None
    stale_after_seconds: float = 15.0


class FeedSupervisor:
    """Supervise adapter tasks, poll MT5, evaluate freshness, and shut down cleanly.

    It accepts adapter objects instead of constructing provider-specific feeds, which
    keeps lifecycle behavior testable and avoids any order/trading interfaces.
    """

    def __init__(
        self,
        *,
        kraken_adapter: Any | None = None,
        mt5_adapter: Any | None = None,
        pipeline: Any | None = None,
        health_check_interval_seconds: float = 2.0,
        health_snapshot_path: str | Path | None = None,
        snapshot_path: str | Path | None = None,
    ) -> None:
        if health_check_interval_seconds <= 0:
            raise ValueError("health_check_interval_seconds must be positive")
        self.kraken_adapter = kraken_adapter
        self.mt5_adapter = mt5_adapter
        self.pipeline = pipeline
        self.health_check_interval_seconds = health_check_interval_seconds
        self.health_snapshot_path = Path(health_snapshot_path) if health_snapshot_path else None
        self.snapshot_path = Path(snapshot_path) if snapshot_path is not None else None
        self._tasks: list[asyncio.Task[None]] = []
        self._stop_event = asyncio.Event()
        self.running = False

    async def _mt5_loop(self) -> None:
        adapter = self.mt5_adapter
        while not self._stop_event.is_set():
            await adapter.poll_once()
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(), timeout=adapter.poll_interval_seconds
                )
            except asyncio.TimeoutError:
                pass

    async def _health_loop(self) -> None:
        while not self._stop_event.is_set():
            for adapter in (self.kraken_adapter, self.mt5_adapter):
                if adapter is not None:
                    health: FeedHealth = adapter.health
                    health.evaluate()
            if self.snapshot_path is not None:
                await asyncio.to_thread(self.publish_health_snapshot)
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(), timeout=self.health_check_interval_seconds
                )
            except asyncio.TimeoutError:
                pass

    def _write_snapshot_file(self) -> None:
        """Write health snapshot atomically for read-only dashboard consumption."""
        path = self.health_snapshot_path
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "feeds": [asdict(snapshot) for snapshot in self.health_snapshot()],
        }
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        temporary.replace(path)

    async def _write_health_snapshot(self) -> None:
        if self.health_snapshot_path is not None:
            await asyncio.to_thread(self._write_snapshot_file)

    async def run(self) -> None:
        """Start configured feed loops and await their lifetime."""
        if self.running:
            raise RuntimeError("FeedSupervisor is already running")
        if self.kraken_adapter is None and self.mt5_adapter is None:
            raise ValueError("at least one feed adapter must be configured")
        self.running = True
        self._stop_event.clear()
        try:
            if self.kraken_adapter is not None:
                self._tasks.append(asyncio.create_task(
                    self.kraken_adapter.run(), name="feed-kraken-btc-spot"
                ))
            if self.mt5_adapter is not None:
                self._tasks.append(asyncio.create_task(
                    self._mt5_loop(), name="feed-mt5-polling"
                ))
            self._tasks.append(asyncio.create_task(
                self._health_loop(), name="feed-health-monitor"
            ))
            if self.pipeline is not None:
                self._tasks.append(asyncio.create_task(
                    self.pipeline.run(), name="market-event-pipeline"
                ))
            # Feed tasks are long-running. If any ends unexpectedly, surface the
            # failure and initiate coordinated shutdown of the remaining tasks.
            done, _pending = await asyncio.wait(
                self._tasks, return_when=asyncio.FIRST_COMPLETED
            )
            for task in done:
                if task.cancelled():
                    continue
                exception = task.exception()
                if exception is not None:
                    raise exception
        finally:
            await self.stop()

    async def stop(self) -> None:
        """Request stop, invoke adapter stop hooks, cancel tasks, and await them."""
        self._stop_event.set()
        for adapter in (self.kraken_adapter, self.mt5_adapter):
            if adapter is not None:
                stop = getattr(adapter, "stop", None)
                if callable(stop):
                    stop()
        if self.pipeline is not None:
            pipeline_stop = getattr(self.pipeline, "stop", None)
            if callable(pipeline_stop):
                pipeline_stop()
        current = asyncio.current_task()
        for task in self._tasks:
            if task is not current and not task.done():
                task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        await self._write_health_snapshot()
        self._tasks.clear()
        self.running = False

    def publish_health_snapshot(self) -> Path | None:
        """Atomically publish a JSON snapshot for read-only dashboard consumers."""
        if self.snapshot_path is None:
            return None
        target = self.snapshot_path
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "supervisor_running": self.running,
            "feeds": [
                {
                    "source": item.source,
                    "state": item.state,
                    "last_error": item.last_error,
                    "quotes_published": item.quotes_published,
                    "errors": item.errors,
                    "quote_age_seconds": item.quote_age_seconds,
                    "stale_after_seconds": item.stale_after_seconds,
                }
                for item in self.health_snapshot()
            ],
        }
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, target)
        return target

    def health_snapshot(self) -> tuple[FeedHealthSnapshot, ...]:
        """Return compact provider status without mutating feed state."""
        snapshots: list[FeedHealthSnapshot] = []
        for adapter in (self.kraken_adapter, self.mt5_adapter):
            if adapter is None:
                continue
            health = adapter.health
            snapshots.append(FeedHealthSnapshot(
                source=health.source,
                state=health.state.value if isinstance(health.state, FeedState) else str(health.state),
                last_error=health.last_error,
                quotes_published=int(getattr(adapter, "quotes_published", 0)),
                errors=int(getattr(adapter, "errors", 0)),
                quote_age_seconds=(
                    max(0.0, time.monotonic() - health.last_received_monotonic)
                    if health.last_received_monotonic is not None else None
                ),
                stale_after_seconds=float(health.stale_after_seconds),
            ))
        return tuple(snapshots)
