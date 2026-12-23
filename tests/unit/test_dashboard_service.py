from datetime import datetime, timezone

from intraday_radar.adapters.alert_repository import SQLiteAlertRepository
from intraday_radar.application.alert_engine import Alert, RuleType
from intraday_radar.application.dashboard_service import dashboard_summary, fetch_alerts

STAMP = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def sample(alert_id: str, instrument: str = "BTC/USD", source: str = "Kraken") -> Alert:
    return Alert(alert_id, "rule-price", instrument, source, RuleType.PRICE_ABOVE,
                 "price crossed threshold", 70100.0, 70000.0, STAMP, STAMP, "event-1")


def test_fetch_alerts_returns_repository_rows(tmp_path):
    db = tmp_path / "alerts.sqlite"
    repo = SQLiteAlertRepository(db)
    repo.save(sample("alert-1"))
    repo.save(sample("alert-2", "EURUSD", "MT5"))
    rows = fetch_alerts(db, instrument="BTC/USD", limit=100)
    assert len(rows) == 1
    assert rows[0]["alert_id"] == "alert-1"


def test_dashboard_summary_counts_unique_dimensions():
    rows = [
        {"instrument": "BTC/USD", "source": "Kraken", "rule_id": "r1"},
        {"instrument": "BTC/USD", "source": "Kraken", "rule_id": "r2"},
        {"instrument": "EURUSD", "source": "MT5", "rule_id": "r1"},
    ]
    assert dashboard_summary(rows) == {
        "loaded_alerts": 3, "unique_instruments": 2,
        "unique_sources": 2, "unique_rules": 2,
    }


def test_dashboard_summary_empty_rows():
    assert dashboard_summary([]) == {
        "loaded_alerts": 0, "unique_instruments": 0,
        "unique_sources": 0, "unique_rules": 0,
    }
