from __future__ import annotations

import asyncio
import json

import pytest

from intraday_radar.application.feed_supervisor import FeedSupervisor
from intraday_radar.application.market_event import FeedHealth


class E2EFakeAdapter:
    """Deterministic adapter for feed health validation."""

    def __init__(self, source: str):
        self.health = FeedHealth(source)
        self.quotes_published = 3
        self.errors = 0
        self.stopped = False

    def stop(self):
        self.stopped = True


@pytest.mark.e2e
def test_e2e_supervisor_writes_health_snapshot_on_shutdown(tmp_path):
    adapter = E2EFakeAdapter("E2E_SIMULATION")
    adapter.health.mark_quote_received()

    snapshot_path = tmp_path / "health" / "feed_health.json"

    supervisor = FeedSupervisor(
        kraken_adapter=adapter,
        health_snapshot_path=snapshot_path,
    )

    asyncio.run(supervisor.stop())

    assert adapter.stopped
    assert snapshot_path.exists()

    payload = json.loads(snapshot_path.read_text(encoding="utf-8"))

    assert "generated_at_utc" in payload
    assert len(payload["feeds"]) == 1

    feed = payload["feeds"][0]

    assert feed["source"] == "E2E_SIMULATION"
    assert feed["quotes_published"] == 3
    assert feed["errors"] == 0
    assert feed["quote_age_seconds"] is not None
    assert feed["stale_after_seconds"] > 0

    assert not snapshot_path.with_suffix(".json.tmp").exists()


@pytest.mark.e2e
def test_e2e_supervisor_publishes_dashboard_health_snapshot(tmp_path):
    adapter = E2EFakeAdapter("E2E_SIMULATION")
    adapter.health.mark_quote_received()

    snapshot_path = tmp_path / "dashboard_health.json"

    supervisor = FeedSupervisor(
        kraken_adapter=adapter,
        snapshot_path=snapshot_path,
    )

    result = supervisor.publish_health_snapshot()

    assert result == snapshot_path
    assert snapshot_path.exists()

    payload = json.loads(snapshot_path.read_text(encoding="utf-8"))

    assert payload["supervisor_running"] is False
    assert len(payload["feeds"]) == 1
    assert payload["feeds"][0]["source"] == "E2E_SIMULATION"
    assert payload["feeds"][0]["quotes_published"] == 3
    assert payload["feeds"][0]["errors"] == 0
