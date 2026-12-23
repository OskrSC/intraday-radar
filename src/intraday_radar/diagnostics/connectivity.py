from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class ConnectivityResult:
    provider: str
    status: str
    started_at_utc: str
    finished_at_utc: str
    duration_seconds: float
    messages_received: int
    errors: tuple[str, ...]
    details: dict[str, object]

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
