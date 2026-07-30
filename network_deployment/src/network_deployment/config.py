"""Shared deployment and scoring constants."""

from __future__ import annotations

NF_HEALTH_TIMEOUT_S: float = 120.0
NF_HEALTH_POLL_S: float = 2.0
UPF_OGSTUN_WAIT_S: int = 30
DEFAULT_PROBE_ATTEMPTS: int = 3
GBR_FIVE_QI = frozenset({1, 2, 3, 4, 5, 65, 66, 67, 80, 82, 83, 84, 85, 86})

BOUND_KEYS: list[str] = ["latency_ms", "uplink_mbps", "downlink_mbps"]
PARAM_SHORT_NAMES: list[str] = ["Latency", "Uplink", "Downlink"]
LATENCY_KEY: str = BOUND_KEYS[0]
