from __future__ import annotations

import asyncio
import csv

import pytest


@pytest.mark.e2e
def test_e2e_sqlite_alert_export_matches_persisted_data(
    e2e_components,
    e2e_event_factory,
    tmp_path,
):
    components = e2e_components

    event = e2e_event_factory(
        event_id="e2e-export-001",
        last=72000,
        spread_usd=1,
    )

    generated = asyncio.run(
        components["pipeline"].process_event(event)
    )

    assert len(generated) == 1

    repository = components["repository"]

    database_rows = repository.list_alerts()
    assert len(database_rows) == 1

    csv_path = tmp_path / "e2e_alerts.csv"

    exported_count = repository.export_csv(csv_path)

    assert exported_count == 1
    assert csv_path.exists()

    with csv_path.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as file:
        csv_rows = list(csv.DictReader(file))

    assert len(csv_rows) == 1
    assert csv_rows[0]["alert_id"] == database_rows[0]["alert_id"]
    assert csv_rows[0]["rule_id"] == database_rows[0]["rule_id"]
    assert csv_rows[0]["instrument"] == database_rows[0]["instrument"]
    assert csv_rows[0]["event_id"] == database_rows[0]["event_id"]


@pytest.mark.e2e
def test_e2e_duplicate_persistence_is_idempotent(
    e2e_components,
    e2e_event_factory,
):
    components = e2e_components

    event = e2e_event_factory(
        event_id="e2e-duplicate-001",
        last=73000,
        spread_usd=1,
    )

    pipeline = components["pipeline"]

    first = asyncio.run(pipeline.process_event(event))

    # Simulate a replay after clearing the engine cooldown.
    pipeline.engine._last_alert_at.clear()

    second = asyncio.run(pipeline.process_event(event))

    assert len(first) == 1
    assert len(second) == 1

    assert components["repository"].count() == 1
    assert pipeline.metrics.alerts_persisted == 1
    assert pipeline.metrics.persistence_duplicates == 1
