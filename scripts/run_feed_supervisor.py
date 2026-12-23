"""Start live data-only feeds under FeedSupervisor (Kraken and/or MT5)."""
from __future__ import annotations
import argparse
import asyncio
import logging
from pathlib import Path
import signal

from intraday_radar.adapters.market_data_adapters import KrakenBtcSpotAdapter, Mt5MarketDataAdapter
from intraday_radar.application.bootstrap import build_services
from intraday_radar.application.feed_supervisor import FeedSupervisor

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

async def main_async(config_path: Path, feeds: str) -> None:
    services = build_services(config_path)
    config = services.config
    selected = {part.strip().lower() for part in feeds.split(",") if part.strip()}
    if not selected or not selected <= {"kraken", "mt5"}:
        raise ValueError("--feeds must be kraken, mt5, or kraken,mt5")
    kraken = KrakenBtcSpotAdapter(
        services.queue,
        stale_after_seconds=15,
    ) if "kraken" in selected else None
    mt5_symbols = ["EURUSD", "USDJPY"]
    mt5 = Mt5MarketDataAdapter(services.queue, mt5_symbols) if "mt5" in selected else None
    snapshot_path = Path(str(config.runtime.database_path)).parent / "feed_health.json"
    if not snapshot_path.is_absolute():
        snapshot_path = Path(config_path).resolve().parent.parent / snapshot_path
    supervisor = FeedSupervisor(
        kraken_adapter=kraken, mt5_adapter=mt5, pipeline=services.pipeline,
        snapshot_path=snapshot_path,
    )
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, lambda: asyncio.create_task(supervisor.stop()))
        except (NotImplementedError, RuntimeError):
            # Windows event loops may not support add_signal_handler.
            pass
    try:
        await supervisor.run()
    finally:
        for status in supervisor.health_snapshot():
            logging.info("feed health: %s", status)


def main() -> int:
    parser = argparse.ArgumentParser(description="Supervise live data-only market feeds")
    parser.add_argument("--config", default="config/phase0.yaml")
    parser.add_argument("--feeds", default="kraken", help="kraken, mt5, or kraken,mt5")
    args = parser.parse_args()
    asyncio.run(main_async(Path(args.config), args.feeds))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
