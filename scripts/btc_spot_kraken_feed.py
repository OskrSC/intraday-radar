"""
Kraken-only BTC/USD Spot feed for intraday_radar Phase 0.
Public market data only: no credentials, orders, or Coinbase integration.

Run from repository root:
    python scripts\btc_spot_kraken_feed.py --duration-sec 600
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import websockets

LOG = logging.getLogger("intraday_radar.btc.kraken")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class BtcQuote:
    provider: str
    symbol: str
    bid: float
    ask: float
    last: float | None
    exchange_timestamp: str | None
    received_at_utc: str
    received_monotonic: float

    @property
    def spread_usd(self) -> float:
        return self.ask - self.bid

    def validate(self, max_spread_usd: float) -> tuple[bool, str | None]:
        if self.symbol != "BTC/USD":
            return False, "unexpected_symbol"
        if self.bid <= 0 or self.ask <= 0 or self.bid >= self.ask:
            return False, "invalid_bid_ask"
        if self.spread_usd > max_spread_usd:
            return False, "spread_exceeded"
        if self.last is not None and self.last <= 0:
            return False, "invalid_last"
        return True, None


def parse_kraken_ticker(message: dict[str, Any]) -> BtcQuote | None:
    """Parse Kraken WS v2 ticker messages; ignore acknowledgements and other channels."""
    if message.get("channel") != "ticker":
        return None
    rows = message.get("data")
    if not isinstance(rows, list):
        return None
    for row in rows:
        if not isinstance(row, dict) or row.get("symbol") != "BTC/USD":
            continue
        try:
            return BtcQuote(
                provider="Kraken",
                symbol="BTC/USD",
                bid=float(row["bid"]),
                ask=float(row["ask"]),
                last=float(row["last"]) if row.get("last") is not None else None,
                exchange_timestamp=row.get("timestamp"),
                received_at_utc=utc_now(),
                received_monotonic=time.monotonic(),
            )
        except (KeyError, TypeError, ValueError):
            return None
    return None


class KrakenBtcFeed:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.started_monotonic = time.monotonic()
        self.deadline = self.started_monotonic + args.duration_sec
        self.last_quote: BtcQuote | None = None
        self.quotes: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []
        self.connection_attempts = 0
        self.successful_connections = 0
        self.reconnects = 0
        self.valid_quotes = 0
        self.invalid_quotes = 0
        self.errors = 0
        self.last_error: str | None = None
        self.first_quote_latency_ms: float | None = None

    def event(self, event: str, detail: str = "") -> None:
        record = {"at_utc": utc_now(), "event": event, "detail": detail}
        self.events.append(record)
        LOG.info("%s %s", event, detail)

    async def run(self) -> dict[str, Any]:
        uri = "wss://ws.kraken.com/v2"
        while time.monotonic() < self.deadline:
            self.connection_attempts += 1
            attempt_started = time.monotonic()
            self.event("connect_attempt", f"attempt={self.connection_attempts}")
            try:
                async with websockets.connect(
                    uri,
                    open_timeout=self.args.connect_timeout_sec,
                    close_timeout=3,
                    ping_interval=20,
                    ping_timeout=20,
                    max_size=2**20,
                ) as ws:
                    self.successful_connections += 1
                    if self.successful_connections > 1:
                        self.reconnects += 1
                    self.event(
                        "connected",
                        f"connect_ms={(time.monotonic()-attempt_started)*1000:.1f}",
                    )
                    await ws.send(json.dumps({
                        "method": "subscribe",
                        "params": {
                            "channel": "ticker",
                            "symbol": ["BTC/USD"],
                            "snapshot": True,
                        },
                    }))
                    first_quote_started = time.monotonic()
                    while time.monotonic() < self.deadline:
                        remaining = self.deadline - time.monotonic()
                        timeout = min(self.args.stale_sec, max(0.1, remaining))
                        raw = await asyncio.wait_for(ws.recv(), timeout=timeout)
                        message = json.loads(raw)
                        quote = parse_kraken_ticker(message)
                        if quote is None:
                            # Record subscription rejection instead of silently treating as feed healthy.
                            if message.get("method") == "subscribe" and message.get("success") is False:
                                raise RuntimeError(f"subscription_rejected: {message}")
                            continue
                        valid, reason = quote.validate(self.args.max_spread_usd)
                        if not valid:
                            self.invalid_quotes += 1
                            self.event("invalid_quote", reason or "unknown")
                            continue
                        if self.first_quote_latency_ms is None:
                            self.first_quote_latency_ms = (
                                time.monotonic() - first_quote_started
                            ) * 1000
                            self.event(
                                "first_valid_quote",
                                f"latency_ms={self.first_quote_latency_ms:.1f}",
                            )
                        self.valid_quotes += 1
                        self.last_quote = quote
                        self.quotes.append({
                            "provider": quote.provider,
                            "symbol": quote.symbol,
                            "bid": quote.bid,
                            "ask": quote.ask,
                            "last": quote.last,
                            "spread_usd": quote.spread_usd,
                            "exchange_timestamp": quote.exchange_timestamp,
                            "received_at_utc": quote.received_at_utc,
                        })
                        if len(self.quotes) > 5000:
                            self.quotes = self.quotes[-2500:]
                        print(
                            f"{quote.received_at_utc} | BTC/USD "
                            f"bid={quote.bid:.2f} ask={quote.ask:.2f} "
                            f"last={quote.last or float('nan'):.2f} "
                            f"spread={quote.spread_usd:.2f}"
                        )
                if time.monotonic() < self.deadline:
                    self.last_error = "connection_closed"
                    self.errors += 1
                    self.event("connection_closed", "server/client closed connection")
            except asyncio.TimeoutError:
                self.errors += 1
                self.last_error = f"stale_timeout_{self.args.stale_sec}s"
                self.event("stale_timeout", self.last_error)
            except Exception as exc:
                self.errors += 1
                self.last_error = f"{type(exc).__name__}: {exc}"
                self.event("feed_error", self.last_error)
            if time.monotonic() < self.deadline:
                await asyncio.sleep(min(self.args.retry_delay_sec, max(0, self.deadline-time.monotonic())))

        elapsed = time.monotonic() - self.started_monotonic
        final_age = (
            time.monotonic() - self.last_quote.received_monotonic
            if self.last_quote is not None else None
        )
        healthy_at_end = (
            self.last_quote is not None and final_age is not None
            and final_age <= self.args.stale_sec
        )
        return {
            "generated_at_utc": utc_now(),
            "validation_scope": "Kraken public BTC/USD Spot ticker only; data-only; no order execution",
            "configuration": {
                "duration_sec": self.args.duration_sec,
                "stale_sec": self.args.stale_sec,
                "connect_timeout_sec": self.args.connect_timeout_sec,
                "retry_delay_sec": self.args.retry_delay_sec,
                "max_spread_usd": self.args.max_spread_usd,
                "provider": "Kraken WebSocket v2",
            },
            "elapsed_sec": round(elapsed, 3),
            "status": "PASS" if self.valid_quotes > 0 else "FAIL",
            "health_at_end": "HEALTHY" if healthy_at_end else "STALE_OR_UNAVAILABLE",
            "metrics": {
                "connection_attempts": self.connection_attempts,
                "successful_connections": self.successful_connections,
                "reconnects": self.reconnects,
                "valid_quotes": self.valid_quotes,
                "invalid_quotes": self.invalid_quotes,
                "errors": self.errors,
                "last_error": self.last_error,
                "first_quote_latency_ms": round(self.first_quote_latency_ms, 3)
                    if self.first_quote_latency_ms is not None else None,
                "last_quote_age_sec": round(final_age, 3) if final_age is not None else None,
            },
            "last_quote": asdict(self.last_quote) if self.last_quote else None,
            "quote_samples": self.quotes,
            "events": self.events,
        }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--duration-sec", type=float, default=600)
    parser.add_argument("--stale-sec", type=float, default=15)
    parser.add_argument("--connect-timeout-sec", type=float, default=12)
    parser.add_argument("--retry-delay-sec", type=float, default=2)
    parser.add_argument("--max-spread-usd", type=float, default=5)
    parser.add_argument("--output", default="reports/phase0/btc_spot_kraken_feed.json")
    args = parser.parse_args()
    if args.duration_sec <= 0 or args.stale_sec <= 0 or args.connect_timeout_sec <= 0:
        parser.error("duration, stale threshold, and connect timeout must be positive")
    if args.retry_delay_sec < 0 or args.max_spread_usd <= 0:
        parser.error("retry delay must be non-negative and max spread positive")
    return args


async def main() -> None:
    args = parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    feed = KrakenBtcFeed(args)
    report = await feed.run()
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"\nReport: {output.resolve()}")
    print(
        f"Status: {report['status']} | health={report['health_at_end']} "
        f"| valid_quotes={report['metrics']['valid_quotes']}"
    )


if __name__ == "__main__":
    asyncio.run(main())
