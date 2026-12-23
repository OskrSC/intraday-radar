from datetime import datetime, timezone

from intraday_radar.adapters.alert_repository import SQLiteAlertRepository
from intraday_radar.application.alert_engine import Alert, RuleType

STAMP = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def sample(alert_id: str = "e1:r1", instrument: str = "BTC/USD") -> Alert:
    return Alert(alert_id, "r1", instrument, "Kraken", RuleType.PRICE_ABOVE,
                 "BTC/USD price 101 is above 100", 101.0, 100.0, STAMP, STAMP, "e1")


def test_save_idempotent_and_query_filters(tmp_path):
    repo = SQLiteAlertRepository(tmp_path / "db" / "alerts.sqlite")
    assert repo.save(sample()) is True
    assert repo.save(sample()) is False
    assert repo.save(sample("e2:r1", "ETH/USD")) is True
    assert repo.count() == 2
    filtered = repo.list_alerts(instrument="BTC/USD", rule_id="r1")
    assert len(filtered) == 1
    assert filtered[0]["alert_id"] == "e1:r1"


def test_export_csv_creates_file(tmp_path):
    repo = SQLiteAlertRepository(tmp_path / "alerts.sqlite")
    repo.save(sample())
    target = tmp_path / "exports" / "alerts.csv"
    assert repo.export_csv(target, instrument="BTC/USD") == 1
    content = target.read_text(encoding="utf-8-sig")
    assert "alert_id" in content
    assert "e1:r1" in content


def test_limit_offset_validation(tmp_path):
    repo = SQLiteAlertRepository(tmp_path / "alerts.sqlite")
    try:
        repo.list_alerts(limit=0)
    except ValueError as exc:
        assert "limit" in str(exc)
    else:
        raise AssertionError("Expected ValueError")
