from datetime import datetime, timedelta, timezone
import pytest
from intraday_radar.application.economic_context import (
    EconomicRelease, Impact, NewsItem, classify_asset_relevance, normalize_release,
    news_relevance, release_relevance, stable_news_id, upcoming_releases,
)

NOW = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)

def test_normalize_release_and_extra_metadata():
    r = normalize_release({"event_id":"cpi-us", "title":"US CPI inflation", "country":"US", "currency":"USD", "scheduled_at_utc":"2026-12-14T13:00:00Z", "impact":"high", "forecast":2.8, "vendor_code":"x"}, "sample")
    assert r.impact is Impact.HIGH and r.forecast == 2.8 and r.metadata["vendor_code"] == "x"
    assert "USD" in release_relevance(r)

def test_normalize_rejects_invalid_impact():
    with pytest.raises(ValueError):
        normalize_release({"event_id":"x","title":"t","country":"US","currency":"USD","scheduled_at_utc":NOW,"impact":"critical"}, "source")

def test_release_requires_timezone_aware_datetime():
    with pytest.raises(ValueError, match="timezone-aware"):
        EconomicRelease("id","title","US","USD",datetime(2026,1,1),Impact.LOW,"source")

def test_news_relevance_and_tags_are_deduplicated():
    n=NewsItem("id","Federal Reserve signals rates; bitcoin rises",NOW,"wire",tags=("BTC","USD"))
    labels=news_relevance(n)
    assert "USD" in labels and "BTC" in labels and labels.count("BTC")==1

def test_stable_news_id_reproducible_and_normalized():
    assert stable_news_id("Wire","Headline",NOW)==stable_news_id("wire"," headline ",NOW)

def test_upcoming_releases_horizon_and_order():
    rows=[EconomicRelease("later","later","US","USD",NOW+timedelta(hours=3),Impact.HIGH,"x"), EconomicRelease("soon","soon","US","USD",NOW+timedelta(hours=1),Impact.LOW,"x"), EconomicRelease("past","past","US","USD",NOW-timedelta(seconds=1),Impact.LOW,"x")]
    assert [r.event_id for r in upcoming_releases(rows,now=NOW,horizon_hours=2)]==["soon"]

def test_classification_is_case_insensitive():
    assert classify_asset_relevance("FED announces rate hike") == ("USD",)
