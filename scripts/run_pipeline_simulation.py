"""Run a deterministic sample through the configured pipeline."""
from __future__ import annotations
import argparse
import asyncio
from datetime import datetime, timezone
from pathlib import Path
import uuid
from intraday_radar.application.bootstrap import build_services
from intraday_radar.application.market_event import EventKind, MarketEvent

async def run_simulation(config_path: Path) -> int:
    services = build_services(config_path)
    now = datetime.now(timezone.utc)
    event = MarketEvent(event_id=str(uuid.uuid4()), kind=EventKind.QUOTE,
        source="SIMULATION", instrument="BTC/USD", event_time_utc=now,
        received_time_utc=now, payload={"bid":70001.0,"ask":70003.0,"last":70002.0,"spread_usd":2.0})
    await services.queue.publish(event)
    alerts = await services.pipeline.process_next()
    print(f"mode={services.config.runtime.mode}")
    print(f"events_processed={services.pipeline.metrics.events_processed}")
    print(f"alerts_generated={services.pipeline.metrics.alerts_generated}")
    print(f"alerts_persisted={services.pipeline.metrics.alerts_persisted}")
    print(f"database={services.repository.database_path}")
    for alert in alerts:
        print(f"[{alert.rule_id}] {alert.message}")
    return 0

def main() -> int:
    parser = argparse.ArgumentParser(description="Intraday Radar pipeline simulation")
    parser.add_argument("--config", default="config/phase0.yaml")
    args = parser.parse_args()
    return asyncio.run(run_simulation(Path(args.config)))

if __name__ == "__main__":
    raise SystemExit(main())
