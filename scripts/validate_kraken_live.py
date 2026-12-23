from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from intraday_radar.diagnostics import summarize_latency, validate_timestamp
from intraday_radar.diagnostics.connectivity import utc_now_iso


def parse_timestamp(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None

    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


async def run_validation(
    duration: int,
    max_age: float,
    reconnect_attempts: int,
) -> dict[str, object]:
    try:
        import websockets
    except ImportError:
        return {
            "provider": "kraken",
            "status": "BLOCKED",
            "reason": "missing_dependency_websockets",
        }

    started = utc_now_iso()
    start_mono = time.monotonic()
    deadline = start_mono + duration

    latencies: list[float] = []
    ages: list[float] = []
    errors: list[str] = []
    messages = 0
    connections = 0
    reconnects = 0
    valid_timestamps = 0
    stale_timestamps = 0
    future_timestamps = 0

    url = "wss://ws.kraken.com/v2"

    while time.monotonic() < deadline:
        try:
            async with websockets.connect(
                url,
                open_timeout=12,
                close_timeout=5,
                ping_interval=20,
                ping_timeout=20,
            ) as ws:
                connections += 1

                await ws.send(json.dumps({
                    "method": "subscribe",
                    "params": {
                        "channel": "ticker",
                        "symbol": ["BTC/USD"],
                        "snapshot": True,
                    },
                }))

                while time.monotonic() < deadline:
                    received_at = time.monotonic()
                    remaining = deadline - received_at
                    if remaining <= 0:
                        break

                    try:
                        raw = await asyncio.wait_for(
                            ws.recv(), timeout=min(10, remaining)
                        )
                    except asyncio.TimeoutError:
                        errors.append("receive_timeout")
                        break

                    latency_ms = (time.monotonic() - received_at) * 1000
                    latencies.append(latency_ms)
                    messages += 1

                    try:
                        payload = json.loads(raw)
                    except json.JSONDecodeError:
                        errors.append("invalid_json")
                        continue

                    if payload.get("channel") != "ticker":
                        continue

                    for item in payload.get("data", []):
                        if item.get("symbol") != "BTC/USD":
                            continue

                        timestamp = parse_timestamp(item.get("timestamp"))
                        result = validate_timestamp(
                            timestamp,
                            max_age_seconds=max_age,
                        )

                        if result.age_seconds is not None:
                            ages.append(result.age_seconds)

                        if result.valid:
                            valid_timestamps += 1
                        elif result.future:
                            future_timestamps += 1
                        elif result.stale:
                            stale_timestamps += 1

        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {exc}")

        if time.monotonic() >= deadline:
            break

        if connections <= reconnect_attempts:
            reconnects += 1
            await asyncio.sleep(2)
        else:
            break

    elapsed = time.monotonic() - start_mono
    latency = summarize_latency(latencies)

    if valid_timestamps and not errors:
        status = "PASS"
    elif valid_timestamps:
        status = "PARTIAL"
    elif connections == 0:
        status = "FAIL"
    else:
        status = "NO_VALID_DATA"

    return {
        "provider": "kraken",
        "status": status,
        "started_at_utc": started,
        "finished_at_utc": utc_now_iso(),
        "duration_seconds": round(elapsed, 3),
        "symbol": "BTC/USD",
        "connections": connections,
        "reconnects": reconnects,
        "messages_received": messages,
        "valid_timestamps": valid_timestamps,
        "stale_timestamps": stale_timestamps,
        "future_timestamps": future_timestamps,
        "timestamp_age_seconds": ages,
        "latency": latency.__dict__,
        "errors": errors,
        "read_only": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=120)
    parser.add_argument("--max-age", type=float, default=15)
    parser.add_argument("--reconnect-attempts", type=int, default=3)
    args = parser.parse_args()

    if args.duration < 1:
        parser.error("--duration debe ser positivo")

    result = asyncio.run(run_validation(
        args.duration, args.max_age, args.reconnect_attempts
    ))

    output = ROOT / "reports" / "phase15" / "kraken_live.json"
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
