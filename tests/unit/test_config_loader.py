from pathlib import Path
import yaml
import pytest
from intraday_radar.application.config_loader import load_config
from intraday_radar.application.bootstrap import build_services

BASE = {"runtime": {"queue_maxsize": 25, "queue_drop_oldest": False,
                    "database_path": "data/test.sqlite3", "mode": "simulation"},
        "alert_rules": [{"rule_id": "r1", "instrument": "BTC/USD",
                         "rule_type": "PRICE_ABOVE", "threshold": 100,
                         "enabled": True, "cooldown_seconds": 5}]}

def write_config(tmp_path: Path, data: dict) -> Path:
    path = tmp_path / "phase0.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path

def test_load_config_maps_runtime_and_rules(tmp_path):
    cfg = load_config(write_config(tmp_path, BASE))
    assert cfg.runtime.queue_maxsize == 25
    assert cfg.runtime.queue_drop_oldest is False
    assert cfg.runtime.mode == "simulation"
    assert cfg.alert_rules[0].rule_id == "r1"

def test_reject_invalid_runtime_mode(tmp_path):
    data = {**BASE, "runtime": {**BASE["runtime"], "mode": "unknown"}}
    with pytest.raises(ValueError, match="mode"):
        load_config(write_config(tmp_path, data))

def test_reject_duplicate_rule_ids(tmp_path):
    data = {**BASE, "alert_rules": [BASE["alert_rules"][0], BASE["alert_rules"][0]]}
    with pytest.raises(ValueError, match="unique"):
        load_config(write_config(tmp_path, data))

def test_build_services_wires_components(tmp_path):
    path = write_config(tmp_path, BASE)
    services = build_services(path)
    assert services.queue.depth == 0
    assert services.engine.rules[0].rule_id == "r1"
    assert services.repository.database_path.endswith("test.sqlite3")
    assert services.pipeline.repository is services.repository
