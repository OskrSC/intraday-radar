from __future__ import annotations
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pytest
import yaml
from streamlit.testing.v1 import AppTest
from intraday_radar.adapters.alert_repository import SQLiteAlertRepository
from intraday_radar.application.alert_engine import Alert, RuleType

ROOT = Path(__file__).resolve().parents[2]
DASHBOARD = ROOT / "dashboard.py"
BASE_TIME = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def disable_dashboard_autorefresh(monkeypatch):
    monkeypatch.setenv("INTRADAY_RADAR_DISABLE_AUTOREFRESH", "1")

def make_alert(i, source="Kraken", instrument="BTC/USD", rule_id="btc_spread_above_3"):
    stamp = BASE_TIME + timedelta(seconds=i)
    return Alert(f"event-{i}:{rule_id}", rule_id, instrument, source, RuleType.SPREAD_ABOVE,
                 f"{instrument} spread exceeds 3", 3.5 + i / 100, 3.0,
                 stamp, stamp + timedelta(milliseconds=250), f"event-{i}")

@pytest.fixture
def env(tmp_path):
    db = tmp_path / "alerts.sqlite3"
    config = tmp_path / "phase0.yaml"
    health = tmp_path / "feed_health.json"
    repo = SQLiteAlertRepository(db)
    for i in range(60):
        repo.save(make_alert(i))
    repo.save(make_alert(100, "SIMULATION", rule_id="simulation_rule"))
    repo.save(make_alert(101, instrument="ETH/USD", rule_id="eth_spread_rule"))
    payload = {"runtime": {"database_path": str(db), "health_snapshot_path": str(health)},
               "alert_rules": [{"rule_id":"btc_spread_above_3","instrument":"BTC/USD"},
                               {"rule_id":"eth_spread_rule","instrument":"ETH/USD"},
                               {"rule_id":"simulation_rule","instrument":"BTC/USD"}]}
    config.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return {"db":db, "config":config, "health":health}

def launch(config):
    app = AppTest.from_file(str(DASHBOARD), default_timeout=20)
    app.run()
    app.sidebar.text_input[0].set_value(str(config))
    app.run()
    return app

def test_main_sections_and_read_only(env):
    app = launch(env["config"])
    assert not app.exception
    assert any("Dashboard operativo" in x.value for x in app.title)
    assert any("Historial de alertas" in x.value for x in app.subheader)
    assert any("solo lectura" in x.value for x in app.caption)

def test_metrics_page_size(env):
    app = launch(env["config"])
    app.sidebar.slider[0].set_value(50)
    app.run()

    metrics = {m.label: m.value for m in app.metric}

    assert metrics["Alertas cargadas"] == "50"
def test_instrument_filter(env):
    app = launch(env["config"])
    app.sidebar.selectbox[0].select("ETH/USD")
    app.run()
    assert {m.label:m.value for m in app.metric}["Alertas cargadas"] == "1"

def test_rule_filter(env):
    app = launch(env["config"])
    app.sidebar.selectbox[1].select("eth_spread_rule")
    app.run()
    assert {m.label:m.value for m in app.metric}["Alertas cargadas"] == "1"

def test_source_filter(env):
    app = launch(env["config"])
    app.sidebar.text_input[1].set_value("SIMULATION")
    app.run()
    assert {m.label:m.value for m in app.metric}["Alertas cargadas"] == "1"

def test_offset_beyond_results_shows_empty_state(env):
    app = launch(env["config"])
    app.sidebar.number_input[0].set_value(500)
    app.run()
    assert {m.label:m.value for m in app.metric}["Alertas cargadas"] == "0"
    assert any("No hay alertas que coincidan" in x.value for x in app.warning)

def test_health_feed_rows(env):
    env["health"].write_text(json.dumps({"generated_at_utc":"2026-12-01T12:00:00Z",
        "feeds":[{"source":"Kraken","state":"CONNECTED","quote_age_seconds":0.4},
                 {"source":"MT5","state":"CONNECTED","quote_age_seconds":0.8}]}), encoding="utf-8")
    app = launch(env["config"])
    assert any("Kraken Â· estado" in m.label for m in app.metric)
    assert any("MT5 Â· estado" in m.label for m in app.metric)

def test_missing_health_is_nonfatal(env):
    app = launch(env["config"])
    assert not app.exception
    assert any("No se encontrÃ³ snapshot de salud" in w.value for w in app.warning)

def test_empty_health_snapshot(env):
    env["health"].write_text('{"feeds":[]}', encoding="utf-8")
    app = launch(env["config"])
    assert any("todavÃ­a no contiene feeds" in w.value for w in app.warning)

def test_invalid_health_snapshot(env):
    env["health"].write_text("{bad json", encoding="utf-8")
    app = launch(env["config"])
    assert not app.exception
    assert any("No fue posible leer el snapshot" in e.value for e in app.error)

def test_missing_config_is_reported(env, tmp_path):
    app = AppTest.from_file(str(DASHBOARD), default_timeout=20)
    app.run()
    app.sidebar.text_input[0].set_value(str(tmp_path / "absent.yaml"))
    app.run()
    assert any("No se encontrÃ³ configuraciÃ³n" in e.value for e in app.error)

def test_export_is_complete_beyond_page_limit(env):
    app = launch(env["config"])
    app.sidebar.slider[0].set_value(50)
    app.run()

    captions = [c.value for c in app.caption]
    buttons = [b.label for b in app.get("download_button")]

    assert any("Vista actual: 50 alertas" in c for c in captions)
    assert any("Export" in c and "62 alertas" in c for c in captions)
    assert any(
        "Descargar CSV completo (62 alertas)" in b
        for b in buttons
    )
def test_export_obeys_source_filter(env):
    app = launch(env["config"])
    app.sidebar.text_input[1].set_value("SIMULATION")
    app.run()
    assert any("ExportaciÃ³n completa: 1 alertas" in c.value for c in app.caption)

def test_dashboard_summary_empty_and_mixed():
    from intraday_radar.application.dashboard_service import dashboard_summary
    assert dashboard_summary([]) == {"loaded_alerts":0,"unique_instruments":0,
                                     "unique_sources":0,"unique_rules":0}
    result = dashboard_summary([{"instrument":"BTC/USD","source":"Kraken","rule_id":"a"},
        {"instrument":"ETH/USD","source":"MT5","rule_id":"b"},
        {"instrument":"BTC/USD","source":"Kraken","rule_id":"b"}])
    assert result == {"loaded_alerts":3,"unique_instruments":2,"unique_sources":2,"unique_rules":2}


