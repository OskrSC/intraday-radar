"""Read-only query helpers for the operational dashboard."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from intraday_radar.adapters.alert_repository import SQLiteAlertRepository


def fetch_alerts(database_path: str | Path, *, instrument: str | None = None,
                 source: str | None = None, rule_id: str | None = None,
                 limit: int = 500, offset: int = 0) -> list[dict[str, str]]:
    """Return persisted alert rows using the repository's validated query API."""
    repository = SQLiteAlertRepository(database_path)
    return repository.list_alerts(instrument=instrument, source=source, rule_id=rule_id,
                                  limit=limit, offset=offset)


def dashboard_summary(rows: list[dict[str, Any]]) -> dict[str, int]:
    """Summarize a currently loaded page of alert rows (not all-time totals)."""
    return {
        "loaded_alerts": len(rows),
        "unique_instruments": len({row.get("instrument", "") for row in rows}),
        "unique_sources": len({row.get("source", "") for row in rows}),
        "unique_rules": len({row.get("rule_id", "") for row in rows}),
    }
