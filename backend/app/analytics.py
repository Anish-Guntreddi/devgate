"""Analytics computation over usage_events.

p50/p95 are computed in Python because SQLite has no ``percentile_cont``. We
fetch the latency_ms values for the requested window (ordered) and compute the
nearest-rank percentile. For very high-volume APIs this would be replaced by a
DB-side percentile (Postgres ``percentile_cont``) or a pre-aggregation rollup;
documented here as the scaling path.
"""

from __future__ import annotations

import datetime as dt
import math
from typing import Optional, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import ApiKey, UsageEvent


def percentile(sorted_values: Sequence[int], pct: float) -> float:
    """Nearest-rank percentile over an already-sorted sequence.

    pct in [0, 100]. Returns 0.0 for an empty sequence.
    """
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    # Nearest-rank: rank = ceil(pct/100 * N), 1-indexed.
    rank = math.ceil((pct / 100.0) * len(sorted_values))
    rank = min(max(rank, 1), len(sorted_values))
    return float(sorted_values[rank - 1])


def _status_bucket(status: int) -> str:
    if 200 <= status < 300:
        return "2xx"
    if 400 <= status < 500:
        return "4xx"
    if status >= 500:
        return "5xx"
    return "other"


def compute_analytics(
    db: Session,
    api_id: int,
    since: Optional[dt.datetime] = None,
    until: Optional[dt.datetime] = None,
    group_by: str = "none",
) -> dict:
    """Aggregate analytics for an API across its keys."""
    stmt = select(UsageEvent).where(UsageEvent.api_id == api_id)
    if since is not None:
        stmt = stmt.where(UsageEvent.ts >= since)
    if until is not None:
        stmt = stmt.where(UsageEvent.ts <= until)
    events = db.execute(stmt).scalars().all()

    total = len(events)
    latencies = sorted(e.latency_ms for e in events)
    error_count = sum(1 for e in events if e.status >= 400)
    error_rate = (error_count / total) if total else 0.0

    by_status = {"2xx": 0, "4xx": 0, "5xx": 0}
    for e in events:
        bucket = _status_bucket(e.status)
        if bucket in by_status:
            by_status[bucket] += 1

    result: dict = {
        "total_requests": total,
        "error_count": error_count,
        "error_rate": round(error_rate, 6),
        "p50_latency_ms": round(percentile(latencies, 50), 3),
        "p95_latency_ms": round(percentile(latencies, 95), 3),
        "by_status": by_status,
    }

    if group_by == "key":
        # Group events by key_id.
        per_key: dict[int, list[UsageEvent]] = {}
        for e in events:
            per_key.setdefault(e.api_key_id, []).append(e)

        prefixes = dict(
            db.execute(
                select(ApiKey.id, ApiKey.prefix).where(ApiKey.api_id == api_id)
            ).all()
        )
        by_key = []
        for key_id, evs in sorted(per_key.items()):
            lats = sorted(ev.latency_ms for ev in evs)
            errs = sum(1 for ev in evs if ev.status >= 400)
            by_key.append(
                {
                    "key_id": key_id,
                    "prefix": prefixes.get(key_id, ""),
                    "requests": len(evs),
                    "error_rate": round(errs / len(evs), 6) if evs else 0.0,
                    "p95_latency_ms": round(percentile(lats, 95), 3),
                }
            )
        result["by_key"] = by_key

    return result
