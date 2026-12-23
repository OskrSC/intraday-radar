"""Integration check: compare an exported alert CSV with persisted SQLite rows.

Run from repository root:
    $env:PYTHONPATH = "src"
    $env:RADAR_DB_PATH = "data/alerts.sqlite3"  # optional
    $env:RADAR_CSV_PATH = "intraday_radar_alerts.csv"  # optional
    python -m pytest tests/integration/test_alert_csv_sqlite_integration.py -v
"""
from __future__ import annotations

import csv
import os
import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.getenv("RADAR_DB_PATH", ROOT / "data" / "alerts.sqlite3"))
CSV_PATH = Path(os.getenv("RADAR_CSV_PATH", ROOT / "intraday_radar_alerts.csv"))

FIELDS = (
    "alert_id",
    "rule_id",
    "instrument",
    "source",
    "rule_type",
    "message",
    "observed_value",
    "threshold",
    "event_time_utc",
    "generated_time_utc",
    "event_id",
)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        assert reader.fieldnames is not None, "CSV has no header"
        missing = set(FIELDS) - set(reader.fieldnames)
        assert not missing, f"CSV missing columns: {sorted(missing)}"
        return [{field: row[field] for field in FIELDS} for row in reader]


def _read_sqlite(path: Path, source: str, rule_id: str, instrument: str) -> list[dict[str, object]]:
    with sqlite3.connect(path) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT alert_id, rule_id, instrument, source, rule_type, message,
                   observed_value, threshold, event_time_utc, generated_time_utc, event_id
            FROM alerts
            WHERE source = ? AND rule_id = ? AND instrument = ?
            ORDER BY generated_time_utc DESC
            """,
            (source, rule_id, instrument),
        ).fetchall()
    return [dict(row) for row in rows]


def _canonical(row: dict[str, object]) -> tuple[object, ...]:
    # SQLite may return numeric values as int/float; CSV values are strings.
    return (
        str(row["alert_id"]),
        str(row["rule_id"]),
        str(row["instrument"]),
        str(row["source"]),
        str(row["rule_type"]),
        str(row["message"]),
        float(row["observed_value"]),
        float(row["threshold"]),
        str(row["event_time_utc"]),
        str(row["generated_time_utc"]),
        str(row["event_id"]),
    )


@pytest.mark.integration
def test_exported_csv_matches_filtered_alerts_persisted_in_sqlite() -> None:
    assert DB_PATH.is_file(), f"SQLite database not found: {DB_PATH}"
    assert CSV_PATH.is_file(), f"Exported CSV not found: {CSV_PATH}"

    exported = _read_csv(CSV_PATH)
    assert exported, "CSV export is empty"

    # Dashboard export currently represents the selected filter set. Infer the
    # filter keys from the CSV, then compare its records to that same SQLite set.
    filter_keys = {
        (row["source"], row["rule_id"], row["instrument"])
        for row in exported
    }
    assert len(filter_keys) == 1, (
        "CSV contains multiple source/rule/instrument groups; "
        "extend the SQL query to compare each group separately."
    )
    source, rule_id, instrument = next(iter(filter_keys))

    persisted = _read_sqlite(DB_PATH, source, rule_id, instrument)

    exported_by_id = {row["alert_id"]: row for row in exported}
    persisted_by_id = {str(row["alert_id"]): row for row in persisted}

    assert len(exported_by_id) == len(exported), "CSV contains duplicate alert_id values"
    assert len(persisted_by_id) == len(persisted), "SQLite query returned duplicate alert_id values"

    csv_ids = set(exported_by_id)
    db_ids = set(persisted_by_id)
    assert csv_ids == db_ids, (
        f"CSV/SQLite ID mismatch. Missing from CSV: {sorted(db_ids - csv_ids)}; "
        f"extra in CSV: {sorted(csv_ids - db_ids)}"
    )

    mismatches: list[str] = []
    for alert_id in sorted(csv_ids):
        csv_row = _canonical(exported_by_id[alert_id])
        db_row = _canonical(persisted_by_id[alert_id])
        if csv_row != db_row:
            mismatches.append(f"{alert_id}: CSV={csv_row!r}; SQLite={db_row!r}")

    assert not mismatches, "CSV fields differ from SQLite rows:\n" + "\n".join(mismatches)
    assert len(exported) == len(persisted), (
        f"Record count differs: CSV={len(exported)}, SQLite={len(persisted)}"
    )
