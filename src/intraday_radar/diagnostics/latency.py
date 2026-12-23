from __future__ import annotations

from dataclasses import dataclass
from statistics import mean


@dataclass(frozen=True)
class LatencySummary:
    samples: int
    minimum_ms: float | None
    average_ms: float | None
    median_ms: float | None
    p95_ms: float | None
    maximum_ms: float | None


def summarize_latency(samples_ms: list[float]) -> LatencySummary:
    if any(value < 0 for value in samples_ms):
        raise ValueError("Latency samples cannot be negative.")

    if not samples_ms:
        return LatencySummary(0, None, None, None, None, None)

    ordered = sorted(float(value) for value in samples_ms)
    count = len(ordered)

    p95_index = max(0, min(count - 1, int(0.95 * count + 0.999999) - 1))

    if count % 2:
        median = ordered[count // 2]
    else:
        median = (ordered[count // 2 - 1] + ordered[count // 2]) / 2

    return LatencySummary(
        samples=count,
        minimum_ms=round(ordered[0], 3),
        average_ms=round(mean(ordered), 3),
        median_ms=round(median, 3),
        p95_ms=round(ordered[p95_index], 3),
        maximum_ms=round(ordered[-1], 3),
    )
