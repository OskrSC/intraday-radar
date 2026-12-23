"""Composition root for the Intraday Radar phase-0 services."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from intraday_radar.adapters.alert_repository import SQLiteAlertRepository
from intraday_radar.application.alert_engine import AlertEngine
from intraday_radar.application.config_loader import AppConfig, load_config
from intraday_radar.application.market_event import BoundedMarketEventQueue
from intraday_radar.application.market_pipeline import MarketEventPipeline

@dataclass(slots=True)
class ApplicationServices:
    config: AppConfig
    queue: BoundedMarketEventQueue
    engine: AlertEngine
    repository: SQLiteAlertRepository
    pipeline: MarketEventPipeline

def build_services(config_path: str | Path) -> ApplicationServices:
    """Build configured services; live feeds are not launched implicitly."""
    config = load_config(config_path)
    queue = BoundedMarketEventQueue(maxsize=config.runtime.queue_maxsize,
                                   drop_oldest=config.runtime.queue_drop_oldest)
    engine = AlertEngine(list(config.alert_rules))
    db_path = Path(config.runtime.database_path)
    if not db_path.is_absolute():
        db_path = Path(config_path).resolve().parent.parent / db_path
    repository = SQLiteAlertRepository(db_path)
    pipeline = MarketEventPipeline(queue, engine, repository)
    return ApplicationServices(config, queue, engine, repository, pipeline)
