"""Normalized economic calendar and news context models (data-only; no trading)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from hashlib import sha256
from typing import Any, Iterable, Mapping


class Impact(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


@dataclass(frozen=True, slots=True)
class EconomicRelease:
    event_id: str
    title: str
    country: str
    currency: str
    scheduled_at_utc: datetime
    impact: Impact
    source: str
    actual: str | float | None = None
    forecast: str | float | None = None
    previous: str | float | None = None
    unit: str | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in ("event_id", "title", "country", "currency", "source"):
            if not getattr(self, name).strip():
                raise ValueError(f"{name} must be non-empty")
        _require_aware(self.scheduled_at_utc, "scheduled_at_utc")


@dataclass(frozen=True, slots=True)
class NewsItem:
    news_id: str
    headline: str
    published_at_utc: datetime
    source: str
    url: str | None = None
    summary: str | None = None
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in ("news_id", "headline", "source"):
            if not getattr(self, name).strip():
                raise ValueError(f"{name} must be non-empty")
        _require_aware(self.published_at_utc, "published_at_utc")


def _require_aware(value: datetime, field_name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")


# Coarse relevance labels are heuristics, not predictions of price direction.
_ASSET_KEYWORDS: dict[str, tuple[str, ...]] = {
    "USD": ("federal reserve", "fed", "fomc", "interest rate", "inflation", "cpi", "pce", "nonfarm", "payroll", "treasury", "dollar"),
    "EUR": ("ecb", "european central bank", "eurozone", "euro area", "germany", "eur"),
    "GBP": ("bank of england", "boe", "uk", "britain", "gbp"),
    "JPY": ("bank of japan", "boj", "japan", "yen", "jpy"),
    "GOLD": ("gold", "bullion", "real yield"),
    "OIL": ("oil", "crude", "opec", "petroleum", "energy"),
    "EQUITIES_US": ("s&p", "nasdaq", "dow", "wall street", "earnings", "equities", "stocks"),
    "BTC": ("bitcoin", "crypto", "cryptocurrency", "btc"),
}


def classify_asset_relevance(text: str) -> tuple[str, ...]:
    """Return deterministic broad asset labels matching headline/title text."""
    normalized = " ".join(text.casefold().split())
    return tuple(asset for asset, words in _ASSET_KEYWORDS.items() if any(word in normalized for word in words))


def stable_news_id(source: str, headline: str, published_at_utc: datetime) -> str:
    """Create reproducible ID when a provider has no identifier."""
    _require_aware(published_at_utc, "published_at_utc")
    raw = f"{source.strip().casefold()}|{headline.strip().casefold()}|{published_at_utc.astimezone(timezone.utc).isoformat()}"
    return sha256(raw.encode("utf-8")).hexdigest()[:24]


def normalize_release(raw: Mapping[str, Any], source: str) -> EconomicRelease:
    """Normalize a mapping with required canonical keys; provider mapping remains explicit."""
    scheduled = raw.get("scheduled_at_utc")
    if isinstance(scheduled, str):
        scheduled = datetime.fromisoformat(scheduled.replace("Z", "+00:00"))
    if not isinstance(scheduled, datetime):
        raise ValueError("scheduled_at_utc must be datetime or ISO-8601 string")
    impact = Impact(str(raw.get("impact", "MEDIUM")).upper())
    known = {"event_id", "title", "country", "currency", "scheduled_at_utc", "impact", "actual", "forecast", "previous", "unit"}
    return EconomicRelease(
        event_id=str(raw.get("event_id", "")).strip(), title=str(raw.get("title", "")).strip(),
        country=str(raw.get("country", "")).strip(), currency=str(raw.get("currency", "")).strip(),
        scheduled_at_utc=scheduled, impact=impact, source=source.strip(),
        actual=raw.get("actual"), forecast=raw.get("forecast"), previous=raw.get("previous"), unit=raw.get("unit"),
        metadata={key: value for key, value in raw.items() if key not in known},
    )


def release_relevance(release: EconomicRelease) -> tuple[str, ...]:
    return classify_asset_relevance(f"{release.title} {release.currency} {release.country}")


def news_relevance(news: NewsItem) -> tuple[str, ...]:
    return tuple(dict.fromkeys((*classify_asset_relevance(news.headline), *(tag.upper() for tag in news.tags))))


def upcoming_releases(releases: Iterable[EconomicRelease], *, now: datetime | None = None, horizon_hours: float = 24) -> list[EconomicRelease]:
    """Filter releases in [now, now+horizon], sorted chronologically."""
    reference = now or datetime.now(timezone.utc)
    _require_aware(reference, "now")
    if horizon_hours < 0:
        raise ValueError("horizon_hours must be >= 0")
    end = reference.astimezone(timezone.utc).timestamp() + horizon_hours * 3600
    return sorted((r for r in releases if reference.astimezone(timezone.utc).timestamp() <= r.scheduled_at_utc.astimezone(timezone.utc).timestamp() <= end), key=lambda r: r.scheduled_at_utc)
