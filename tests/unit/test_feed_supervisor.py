from __future__ import annotations
import asyncio
from types import SimpleNamespace
import pytest
from intraday_radar.application.feed_supervisor import FeedSupervisor
from intraday_radar.application.market_event import FeedHealth, FeedState

class FakeAdapter:
    def __init__(self, source: str):
        self.health = FeedHealth(source)
        self.quotes_published = 4
        self.errors = 1
        self.stopped = False
        self.poll_interval_seconds = .01
    async def run(self):
        await asyncio.Event().wait()
    async def poll_once(self):
        await asyncio.sleep(0)
        return 1
    def stop(self):
        self.stopped = True

class FakePipeline:
    def __init__(self): self.running=False; self.stopped=False
    async def run(self):
        self.running=True
        await asyncio.Event().wait()
    def stop(self): self.stopped=True

@pytest.mark.asyncio
async def test_health_snapshot_is_grounded_in_adapter_metrics():
    kraken=FakeAdapter("Kraken")
    supervisor=FeedSupervisor(kraken_adapter=kraken)
    snapshots=supervisor.health_snapshot()
    assert snapshots[0].source == "Kraken"
    assert snapshots[0].state == FeedState.DISCONNECTED.value
    assert snapshots[0].quotes_published == 4
    assert snapshots[0].errors == 1

@pytest.mark.asyncio
async def test_supervisor_start_and_stop_calls_hooks():
    kraken=FakeAdapter("Kraken")
    mt5=FakeAdapter("MT5")
    pipeline=FakePipeline()
    supervisor=FeedSupervisor(kraken_adapter=kraken, mt5_adapter=mt5,
                              pipeline=pipeline, health_check_interval_seconds=.02)
    task=asyncio.create_task(supervisor.run())
    await asyncio.sleep(.04)
    assert supervisor.running
    await supervisor.stop()
    await task
    assert kraken.stopped and mt5.stopped and pipeline.stopped
    assert not supervisor.running

@pytest.mark.asyncio
async def test_requires_at_least_one_adapter():
    supervisor=FeedSupervisor()
    with pytest.raises(ValueError, match="at least one"):
        await supervisor.run()


def test_publish_health_snapshot_writes_atomic_json(tmp_path):
    import json
    kraken = FakeAdapter("Kraken")
    kraken.health.mark_quote_received()
    supervisor = FeedSupervisor(kraken_adapter=kraken, snapshot_path=tmp_path / "health.json")
    target = supervisor.publish_health_snapshot()
    assert target is not None and target.exists()
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert payload["feeds"][0]["source"] == "Kraken"
    assert payload["feeds"][0]["quotes_published"] == 4
    assert payload["feeds"][0]["quote_age_seconds"] is not None
    assert not target.with_suffix(".json.tmp").exists()
