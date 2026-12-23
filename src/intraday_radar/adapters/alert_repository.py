"""SQLite persistence and CSV export for informational market alerts."""
from __future__ import annotations

import csv
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Iterable

from intraday_radar.application.alert_engine import Alert, RuleType


class SQLiteAlertRepository:
    """Persist alerts with alert_id uniqueness for idempotent inserts."""

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = str(database_path)
        if self.database_path != ":memory:":
            Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS alerts (
                    alert_id TEXT PRIMARY KEY,
                    rule_id TEXT NOT NULL,
                    instrument TEXT NOT NULL,
                    source TEXT NOT NULL,
                    rule_type TEXT NOT NULL,
                    message TEXT NOT NULL,
                    observed_value TEXT NOT NULL,
                    threshold TEXT NOT NULL,
                    event_time_utc TEXT NOT NULL,
                    generated_time_utc TEXT NOT NULL,
                    event_id TEXT NOT NULL,
                    inserted_at_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%f+00:00','now'))
                )
            """)
            connection.execute("CREATE INDEX IF NOT EXISTS idx_alerts_instrument_time ON alerts(instrument, generated_time_utc)")
            connection.execute("CREATE INDEX IF NOT EXISTS idx_alerts_rule_time ON alerts(rule_id, generated_time_utc)")

    @staticmethod
    def _as_text(value: float | str) -> str:
        return str(value)

    def save(self, alert: Alert) -> bool:
        """Return True if inserted, False if this alert_id already exists."""
        values = (
            alert.alert_id, alert.rule_id, alert.instrument, alert.source,
            alert.rule_type.value, alert.message, self._as_text(alert.observed_value),
            self._as_text(alert.threshold), alert.event_time_utc.isoformat(),
            alert.generated_time_utc.isoformat(), alert.event_id,
        )
        with self._connect() as connection:
            cursor = connection.execute("""
                INSERT OR IGNORE INTO alerts (
                    alert_id, rule_id, instrument, source, rule_type, message,
                    observed_value, threshold, event_time_utc, generated_time_utc, event_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, values)
            return cursor.rowcount == 1

    def save_many(self, alerts: Iterable[Alert]) -> int:
        return sum(1 for alert in alerts if self.save(alert))

    def list_alerts(
        self, *, instrument: str | None = None, source: str | None = None,
        rule_id: str | None = None, start_utc: datetime | None = None,
        end_utc: datetime | None = None, limit: int = 500, offset: int = 0,
    ) -> list[dict[str, str]]:
        if limit < 1 or offset < 0:
            raise ValueError("limit must be >= 1 and offset must be >= 0")
        clauses: list[str] = []
        parameters: list[object] = []
        for field, value in (
            ("instrument", instrument),
            ("source", source),
            ("rule_id", rule_id),
):
            if value is not None:
                if field == "source":
                    clauses.append("LOWER(source) = LOWER(?)")
                else:
                    clauses.append(f"{field} = ?")

                parameters.append(value)
        if start_utc is not None:
            clauses.append("generated_time_utc >= ?")
            parameters.append(start_utc.isoformat())
        if end_utc is not None:
            clauses.append("generated_time_utc <= ?")
            parameters.append(end_utc.isoformat())
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        parameters.extend((limit, offset))
        with self._connect() as connection:
            rows = connection.execute(
                f"SELECT alert_id, rule_id, instrument, source, rule_type, message, observed_value, threshold, event_time_utc, generated_time_utc, event_id FROM alerts{where} ORDER BY generated_time_utc DESC LIMIT ? OFFSET ?",
                parameters,
            ).fetchall()
        return [dict(row) for row in rows]

    def count(self, *, instrument: str | None = None) -> int:
        with self._connect() as connection:
            if instrument is None:
                row = connection.execute("SELECT COUNT(*) FROM alerts").fetchone()
            else:
                row = connection.execute("SELECT COUNT(*) FROM alerts WHERE instrument = ?", (instrument,)).fetchone()
        return int(row[0])

    def export_csv(self, destination: str | Path, **filters: object) -> int:
        rows = self.list_alerts(**filters)  # type: ignore[arg-type]
        path = Path(destination)
        path.parent.mkdir(parents=True, exist_ok=True)
        columns = ["alert_id", "rule_id", "instrument", "source", "rule_type", "message", "observed_value", "threshold", "event_time_utc", "generated_time_utc", "event_id"]
        with path.open("w", newline="", encoding="utf-8-sig") as file:
            writer = csv.DictWriter(file, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)
        return len(rows)
