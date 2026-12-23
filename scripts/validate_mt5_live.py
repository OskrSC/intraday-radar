from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from intraday_radar.diagnostics import summarize_latency, validate_timestamp
from intraday_radar.diagnostics.connectivity import utc_now_iso


DEFAULT_SYMBOLS = [
    "EURUSD", "USDJPY", "GBPUSD", "USDCAD", "USDSEK",
    "USDCHF", "VIX", "SP500", "NASDAQ", "GOLD", "OIL",
]


def run_validation(
    duration: int,
    poll_interval: float,
    max_age: float,
    symbols: list[str],
) -> dict[str, object]:
    try:
        import MetaTrader5 as mt5
    except ImportError:
        return {
            "provider": "mt5",
            "status": "BLOCKED",
            "reason": "missing_dependency_MetaTrader5",
        }

    started = utc_now_iso()
    start_mono = time.monotonic()
    deadline = start_mono + duration

    errors: list[str] = []
    symbol_results: dict[str, dict[str, object]] = {}
    latencies: list[float] = []

    initialized = False

    try:
        initialized = bool(mt5.initialize())

        if not initialized:
            return {
                "provider": "mt5",
                "status": "FAIL",
                "reason": "mt5_initialize_failed",
                "last_error": str(mt5.last_error()),
                "started_at_utc": started,
                "finished_at_utc": utc_now_iso(),
                "read_only": True,
            }

        terminal = mt5.terminal_info()
        account = mt5.account_info()

        for symbol in symbols:
            selected = bool(mt5.symbol_select(symbol, True))
            info = mt5.symbol_info(symbol)

            symbol_results[symbol] = {
                "selected": selected,
                "exists": info is not None,
                "ticks_received": 0,
                "valid_timestamps": 0,
                "stale_timestamps": 0,
                "future_timestamps": 0,
                "last_error": None,
            }

        while time.monotonic() < deadline:
            for symbol in symbols:
                if time.monotonic() >= deadline:
                    break

                result = symbol_results[symbol]
                if not result["selected"] or not result["exists"]:
                    continue

                before = time.monotonic()
                tick = mt5.symbol_info_tick(symbol)
                elapsed_ms = (time.monotonic() - before) * 1000
                latencies.append(elapsed_ms)

                if tick is None:
                    result["last_error"] = str(mt5.last_error())
                    continue

                result["ticks_received"] += 1

                timestamp_seconds = getattr(tick, "time_msc", 0) / 1000
                if not timestamp_seconds:
                    timestamp_seconds = getattr(tick, "time", 0)

                timestamp = (
                    datetime.fromtimestamp(timestamp_seconds, timezone.utc)
                    if timestamp_seconds > 0 else None
                )

                check = validate_timestamp(
                    timestamp,
                    max_age_seconds=max_age,
                )

                result["last_timestamp_utc"] = check.timestamp_utc
                result["last_age_seconds"] = check.age_seconds
                result["last_timestamp_status"] = check.reason

                if check.valid:
                    result["valid_timestamps"] += 1
                elif check.future:
                    result["future_timestamps"] += 1
                elif check.stale:
                    result["stale_timestamps"] += 1

            time.sleep(poll_interval)

        total_ticks = sum(
            int(item["ticks_received"])
            for item in symbol_results.values()
        )
        valid_ticks = sum(
            int(item["valid_timestamps"])
            for item in symbol_results.values()
        )
        available = sum(
            1 for item in symbol_results.values()
            if item["exists"] and item["selected"]
        )

        if valid_ticks:
            status = "PASS"
        elif total_ticks:
            status = "NO_VALID_DATA"
        else:
            status = "FAIL"

        return {
            "provider": "mt5",
            "status": status,
            "started_at_utc": started,
            "finished_at_utc": utc_now_iso(),
            "duration_seconds": round(time.monotonic() - start_mono, 3),
            "terminal_connected": bool(
                terminal and getattr(terminal, "connected", False)
            ),
            "account_info_available": account is not None,
            "symbols_requested": len(symbols),
            "symbols_available": available,
            "ticks_received": total_ticks,
            "valid_timestamps": valid_ticks,
            "latency": summarize_latency(latencies).__dict__,
            "symbols": symbol_results,
            "errors": errors,
            "read_only": True,
        }

    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {exc}")
        return {
            "provider": "mt5",
            "status": "ERROR",
            "errors": errors,
            "started_at_utc": started,
            "finished_at_utc": utc_now_iso(),
            "read_only": True,
        }

    finally:
        if initialized:
            mt5.shutdown()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=120)
    parser.add_argument("--poll-interval", type=float, default=1)
    parser.add_argument("--max-age", type=float, default=15)
    parser.add_argument("--symbols", nargs="*", default=DEFAULT_SYMBOLS)
    args = parser.parse_args()

    if args.duration < 1 or args.poll_interval <= 0:
        parser.error("Duración e intervalo deben ser positivos")

    result = run_validation(
        args.duration,
        args.poll_interval,
        args.max_age,
        args.symbols,
    )

    output = ROOT / "reports" / "phase15" / "mt5_live.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(result, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(json.dumps(result, indent=2, ensure_ascii=False))
    print(f"\nReporte: {output}")

    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
