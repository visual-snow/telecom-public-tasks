"""Deterministic verifier for LLM extractions against the raw Orange CFS dict.

Verifies that an ACCEPTed extraction's declared source keys actually exist
in the raw dict, that the claimed [min, max] reconciles with the raw value
under the declared conversion rule, and that the result lies within sanity
bounds. Also scans DROPped samples for SLA-shaped keys that may have been
overlooked.
"""

from __future__ import annotations

import re

_LATENCY_KEYS = {
    "Estimated Network Max Latency (unit: ms)",
    "Max End to End Latency (unit: ms)",
}
_UPLINK_KEYS = {
    "Uplink bit rate (traffic from one device towards the network) (mbit/s)",
    "Minimum Uplink bit rate (traffic from one device towards the network) (mbit/s)",
}
_DOWNLINK_KEYS = {
    "Downlink bit rate (traffic from the network towards one device) (mbit/s)",
    "Minimum Downlink bit rate (traffic from the network towards one device) (mbit/s)",
}

_SLA_KEY_PATTERN = re.compile(r"latency|uplink|downlink|bit\s*rate|throughput", re.I)

_SANITY_BOUNDS = {
    # Latency upper bound is 24 hours: Orange's IoT scenarios include
    # cold-chain monitoring and daily pallet tracking with multi-hour SLAs.
    "latency_ms": (0.001, 86_400_000.0),
    "uplink_mbps": (0.001, 100_000.0),
    "downlink_mbps": (0.001, 100_000.0),
}

_TOL = 0.01


def _expected_range_from_raw(raw_value, key: str) -> tuple[float, float] | None:
    """Apply the declared conversion rule to a raw Orange value."""
    if isinstance(raw_value, list) and len(raw_value) == 2:
        return float(raw_value[0]), float(raw_value[1])
    if isinstance(raw_value, (int, float)):
        v = float(raw_value)
        kl = key.lower()
        if "minimum" in kl:
            return v, v * 2.0
        if "max" in kl or "estimated" in kl:
            return v * 0.5, v
        return v * 0.8, v * 1.2
    return None


def _reconciles(claimed: dict, expected: tuple[float, float]) -> bool:
    return (
        abs(claimed["min"] - expected[0]) <= _TOL
        and abs(claimed["max"] - expected[1]) <= _TOL
    )


def _check_sanity(field: str, value: dict) -> str | None:
    lo, hi = _SANITY_BOUNDS[field]
    if value["min"] >= value["max"]:
        return f"{field} sanity: min ({value['min']}) >= max ({value['max']})"
    if value["min"] < lo or value["max"] > hi:
        return f"{field} sanity: out of bounds ({value['min']}, {value['max']}); allowed [{lo}, {hi}]"
    return None


def verify_accept(extraction: dict, raw: dict) -> dict:
    """Verify that an ACCEPT extraction reconciles with the raw Orange dict."""
    errors: list[str] = []
    field_to_key = {
        "latency_ms": ("latency", _LATENCY_KEYS),
        "uplink_mbps": ("uplink", _UPLINK_KEYS),
        "downlink_mbps": ("downlink", _DOWNLINK_KEYS),
    }

    for field, (sk_name, _allowed) in field_to_key.items():
        source_key = extraction["source_keys"].get(sk_name)
        if source_key is None:
            errors.append(f"{field} source_keys.{sk_name} missing from extraction")
            continue
        if source_key not in raw:
            errors.append(f"{field} source key not in raw: {source_key!r}")
            continue
        expected = _expected_range_from_raw(raw[source_key], source_key)
        if expected is None:
            errors.append(f"{field} raw value at {source_key!r} is not a recognized scalar/range")
            continue
        if not _reconciles(extraction[field], expected):
            errors.append(
                f"{field} does not reconcile: claimed {extraction[field]} vs expected "
                f"{{'min': {expected[0]}, 'max': {expected[1]}}} from {source_key!r}"
            )
        sanity = _check_sanity(field, extraction[field])
        if sanity:
            errors.append(sanity)

    return {"ok": not errors, "errors": errors}


def scan_for_suspicious_drop(raw: dict) -> list[str]:
    """Return SLA-shaped keys present in raw — used to flag DROPs that may be hasty."""
    return [k for k in raw if _SLA_KEY_PATTERN.search(k)]
