"""Provider adapters that publish normalized QUOTE events into the application queue."""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Protocol

from intraday_radar.application.market_event import (
    BoundedMarketEventQueue,
    EventKind,
    FeedHealth,
    FeedState,
    MarketEvent,
)

LOG = logging.getLogger("intraday_radar.adapters")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class EventPublisher(Protocol):
    async def publish(self, event: MarketEvent) -> bool: ...


class KrakenBtcSpotAdapter:
    """Kraken WS v2 public ticker adapter. BTC/USD only, no order capabilities."""

    URI = "wss://ws.kraken.com/v2"

    def __init__(
        self,
        publisher: EventPublisher,
        *,
        stale_after_seconds: float = 15,
        max_spread_usd: float = 5,
        reconnect_delay_seconds: float = 2,
        connect_timeout_seconds: float = 12,
    ) -> None:
        self.publisher = publisher
        self.health = FeedHealth("Kraken", stale_after_seconds)
        self.max_spread_usd = max_spread_usd
        self.reconnect_delay_seconds = reconnect_delay_seconds
        self.connect_timeout_seconds = connect_timeout_seconds
        self.running = False
        self.quotes_published = 0
        self.invalid_quotes = 0
        self.errors = 0
        self.last_latency_ms: float | None = None

    @staticmethod
    def parse(message: dict[str, Any]) -> dict[str, Any] | None:
        if message.get("channel") != "ticker" or not isinstance(message.get("data"), list):
            return None
        for row in message["data"]:
            if not isinstance(row, dict) or row.get("symbol") != "BTC/USD":
                continue
            try:
                bid, ask = float(row["bid"]), float(row["ask"])
                last = float(row["last"]) if row.get("last") is not None else None
                if bid <= 0 or ask <= 0 or bid >= ask or (last is not None and last <= 0):
                    return None
                return {
                    "bid": bid, "ask": ask, "last": last,
                    "exchange_timestamp": row.get("timestamp"),
                    "spread_usd": ask-bid,
                }
            except (KeyError, TypeError, ValueError):
                return None
        return None

    async def run(self, duration_seconds: float | None = None) -> None:
        try:
            import websockets
        except ImportError as exc:
            raise RuntimeError("Install websockets dependency to run Kraken adapter") from exc

        self.running = True
        deadline = time.monotonic() + duration_seconds if duration_seconds else None
        while self.running and (deadline is None or time.monotonic() < deadline):
            try:
                async with websockets.connect(
                    self.URI, open_timeout=self.connect_timeout_seconds,
                    close_timeout=3, ping_interval=20, ping_timeout=20,
                    max_size=2**20,
                ) as ws:
                    self.health.mark_connected()
                    await ws.send(json.dumps({
                        "method": "subscribe",
                        "params": {"channel": "ticker", "symbol": ["BTC/USD"], "snapshot": True},
                    }))
                    while self.running and (deadline is None or time.monotonic() < deadline):
                        wait = self.health.stale_after_seconds
                        if deadline is not None:
                            wait = min(wait, max(0.05, deadline-time.monotonic()))
                        raw = await asyncio.wait_for(ws.recv(), timeout=wait)
                        msg = json.loads(raw)
                        if msg.get("method") == "subscribe" and msg.get("success") is False:
                            raise RuntimeError(f"Kraken subscription rejected: {msg}")
                        parsed = self.parse(msg)
                        if parsed is None:
                            continue
                        if parsed["spread_usd"] > self.max_spread_usd:
                            self.invalid_quotes += 1
                            self.health.mark_error(
                                f"spread_exceeded_{parsed['spread_usd']:.4f}_USD"
                            )
                            continue
                        received = utc_now()
                        exchange_ts = parsed.pop("exchange_timestamp")
                        try:
                            event_time = datetime.fromisoformat(
                                str(exchange_ts).replace("Z", "+00:00")
                            ) if exchange_ts else received
                            if event_time.tzinfo is None:
                                event_time = event_time.replace(tzinfo=timezone.utc)
                        except (ValueError, TypeError):
                            event_time = received
                        event = MarketEvent(
                            event_id=str(uuid.uuid4()),
                            kind=EventKind.QUOTE,
                            source="Kraken",
                            instrument="BTC/USD",
                            event_time_utc=event_time,
                            received_time_utc=received,
                            payload=parsed,
                        )
                        await self.publisher.publish(event)
                        self.quotes_published += 1
                        self.last_latency_ms = event.latency_ms
                        self.health.mark_quote_received(received)
            except asyncio.TimeoutError:
                self.errors += 1
                self.health.mark_error("ticker_stale_timeout")
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.errors += 1
                self.health.mark_error(f"{type(exc).__name__}: {exc}")
                LOG.warning("Kraken adapter failure: %s", self.health.last_error)
            if self.running and (deadline is None or time.monotonic() < deadline):
                self.health.state = FeedState.RECOVERING
                await asyncio.sleep(self.reconnect_delay_seconds)
        self.running = False

    def stop(self) -> None:
        self.running = False


class Mt5MarketDataAdapter:
    """Polling adapter for MT5 terminal quotes; no trading methods are exposed."""

    def __init__(
        self,
        publisher: EventPublisher,
        symbols: list[str],
        *,
        poll_interval_seconds: float = 1.0,
        stale_after_seconds: float = 15,
        mt5_module: Any | None = None,
    ) -> None:
        if not symbols:
            raise ValueError("symbols list must not be empty")
        self.publisher = publisher
        self.symbols = list(dict.fromkeys(symbols))
        self.poll_interval_seconds = poll_interval_seconds
        self.health = FeedHealth("MT5", stale_after_seconds)
        self._mt5 = mt5_module
        self.running = False
        self.quotes_published = 0
        self.errors = 0
        self.last_latency_ms: float | None = None
        self._mt5_initialized = False
        self._mt5_retry_at = 0.0
        self._mt5_retry_delay = 2.0
        self._mt5_retry_max = 30.0
        self._last_logged_error: str | None = None

    def _module(self) -> Any:
        if self._mt5 is None:
            try:
                import MetaTrader5 as mt5
            except ImportError as exc:
                raise RuntimeError(
                    "MetaTrader5 package is required; run this adapter on a supported Windows host "
                    "with the MT5 terminal installed"
                ) from exc
            self._mt5 = mt5
        return self._mt5

    def _ensure_initialized(self) -> Any:
        """Initialize MT5 with bounded exponential retry; tolerate test doubles without initialize()."""
        mt5 = self._module()
        initialize = getattr(mt5, "initialize", None)
        if initialize is None:
            self._mt5_initialized = True
            return mt5
        now = time.monotonic()
        if self._mt5_initialized:
            return mt5
        if now < self._mt5_retry_at:
            raise RuntimeError(
                f"MT5 reconnect cooldown active ({self._mt5_retry_at - now:.1f}s remaining)"
            )
        try:
            result = initialize()
            if result is False:
                error = getattr(mt5, "last_error", lambda: "unknown MT5 error")()
                raise RuntimeError(f"MT5 initialize failed: {error}")
            self._mt5_initialized = True
            self._mt5_retry_delay = 2.0
            self._mt5_retry_at = 0.0
            return mt5
        except Exception:
            self._mt5_retry_at = time.monotonic() + self._mt5_retry_delay
            self._mt5_retry_delay = min(self._mt5_retry_delay * 2, self._mt5_retry_max)
            raise

    def _invalidate_connection(self) -> None:
        if not self._mt5_initialized:
            return
        mt5 = self._module()
        shutdown = getattr(mt5, "shutdown", None)
        if callable(shutdown):
            try:
                shutdown()
            except Exception:
                pass
        self._mt5_initialized = False
        self._mt5_retry_at = time.monotonic() + self._mt5_retry_delay
        self._mt5_retry_delay = min(self._mt5_retry_delay * 2, self._mt5_retry_max)

    def _get_tick(self, symbol: str) -> Any:
        mt5 = self._ensure_initialized()
        if not mt5.symbol_select(symbol, True):
            raise RuntimeError(f"MT5 symbol_select failed for {symbol}: {mt5.last_error()}")
        tick = mt5.symbol_info_tick(symbol)
        if tick is None:
            raise RuntimeError(f"MT5 returned no tick for {symbol}: {mt5.last_error()}")
        return tick

    async def poll_once(self) -> int:
        published = 0
        for symbol in self.symbols:
            try:
                tick = await asyncio.to_thread(self._get_tick, symbol)
                bid, ask = float(tick.bid), float(tick.ask)
                if bid <= 0 or ask <= 0 or bid >= ask:
                    self.errors += 1
                    continue
                time_msc = getattr(tick, "time_msc", None)
                if time_msc:
                    event_time = datetime.fromtimestamp(time_msc / 1000, tz=timezone.utc)
                else:
                    event_time = datetime.fromtimestamp(float(tick.time), tz=timezone.utc)
                received = utc_now()
                event = MarketEvent(
                    event_id=str(uuid.uuid4()),
                    kind=EventKind.QUOTE,
                    source="MT5",
                    instrument=symbol,
                    event_time_utc=event_time,
                    received_time_utc=received,
                    payload={
                        "bid": bid,
                        "ask": ask,
                        "last": float(getattr(tick, "last", 0)) or None,
                        "spread": ask-bid,
                        "volume": float(getattr(tick, "volume", 0)),
                        "time_msc": time_msc,
                    },
                )
                await self.publisher.publish(event)
                published += 1
                self.quotes_published += 1
                self.last_latency_ms = event.latency_ms
                self.health.mark_quote_received(received)
                self._last_logged_error = None
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.errors += 1
                error_text = f"{type(exc).__name__}: {exc}"
                self.health.mark_error(error_text)
                if "No IPC connection" in error_text or "initialize failed" in error_text.lower():
                    self._invalidate_connection()
                if error_text != self._last_logged_error:
                    LOG.warning("MT5 feed unavailable (%s): %s", symbol, error_text)
                    self._last_logged_error = error_text
        if published:
            self.health.mark_connected()
        return published

    async def run(self, duration_seconds: float | None = None) -> None:
        self.running = True
        deadline = time.monotonic() + duration_seconds if duration_seconds else None
        while self.running and (deadline is None or time.monotonic() < deadline):
            await self.poll_once()
            if deadline is not None:
                remaining = deadline-time.monotonic()
                if remaining <= 0:
                    break
                await asyncio.sleep(min(self.poll_interval_seconds, remaining))
            else:
                await asyncio.sleep(self.poll_interval_seconds)
        self.running = False

    def stop(self) -> None:
        self.running = False


async def consume_event_queue(queue: BoundedMarketEventQueue, stop_event: asyncio.Event) -> None:
    """Example consumer: log canonical events; later replaced by alert/rules service."""
    while not stop_event.is_set():
        try:
            event = await asyncio.wait_for(queue.consume(), timeout=0.5)
        except asyncio.TimeoutError:
            continue
        try:
            LOG.info(
                "event=%s source=%s instrument=%s latency_ms=%.1f payload=%s",
                event.event_id, event.source, event.instrument, event.latency_ms, dict(event.payload),
            )
        finally:
            queue.task_done()
