"""Process-global, lock-guarded catalog retrieval metrics for the load test.

The harness reads these numbers to size and judge a run:
  * per-query latency (count + total + max seconds, so mean is derivable),
  * distinct backend query count (without exposing query bodies via /metrics),
  * index build count (how many times a backend (re)built its FTS5 table),
  * (process peak RSS is read at the server edge, not here — it is not catalog
    specific and the stdlib already tracks it.)

Tiny on purpose: a module-level dataclass behind one lock, mutated from the
backend's hot path and snapshotted by the /metrics route. No third-party deps.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field


@dataclass
class CatalogMetrics:
    query_count: int = 0
    query_seconds_total: float = 0.0
    query_seconds_max: float = 0.0
    distinct_query_keys: set[str] = field(default_factory=set)
    build_count: int = 0


_metrics = CatalogMetrics()
_lock = threading.Lock()


def record_query(query_key: str, seconds: float) -> None:
    """Accumulate one catalog query's wall-clock latency and distinct key."""
    with _lock:
        _metrics.query_count += 1
        if query_key:
            _metrics.distinct_query_keys.add(query_key)
        _metrics.query_seconds_total += seconds
        if seconds > _metrics.query_seconds_max:
            _metrics.query_seconds_max = seconds


def record_query_latency(seconds: float) -> None:
    """Accumulate one catalog query's wall-clock latency (seconds)."""
    record_query("", seconds)


def record_index_build() -> None:
    """Count one (re)build of a catalog FTS5 index."""
    with _lock:
        _metrics.build_count += 1


def snapshot() -> dict[str, float | int]:
    """A consistent read of the counters, with mean latency derived."""
    with _lock:
        count = _metrics.query_count
        total = _metrics.query_seconds_total
        return {
            "catalog_query_count": count,
            "catalog_query_seconds_total": round(total, 6),
            "catalog_query_seconds_max": round(_metrics.query_seconds_max, 6),
            "catalog_query_seconds_mean": round(total / count, 6) if count else 0.0,
            "catalog_distinct_query_count": len(_metrics.distinct_query_keys),
            "catalog_index_build_count": _metrics.build_count,
        }


def reset() -> None:
    """Zero every counter — for test isolation only."""
    with _lock:
        _metrics.query_count = 0
        _metrics.query_seconds_total = 0.0
        _metrics.query_seconds_max = 0.0
        _metrics.distinct_query_keys.clear()
        _metrics.build_count = 0
