"""Tests for the deterministic verifier that checks LLM extractions reconcile with raw Orange data."""

from __future__ import annotations

import pytest

from optimal_sla.pipeline.verifier import (
    scan_for_suspicious_drop,
    verify_accept,
)


# ---------------- ACCEPT verification ----------------


def test_verify_accept_passes_for_valid_range_extraction():
    raw = {
        "Estimated Network Max Latency (unit: ms)": [10.0, 20.0],
        "Uplink bit rate (traffic from one device towards the network) (mbit/s)": [2.0, 16.0],
        "Downlink bit rate (traffic from the network towards one device) (mbit/s)": [2.0, 16.0],
    }
    extraction = {
        "verdict": "ACCEPT",
        "latency_ms": {"min": 10.0, "max": 20.0},
        "uplink_mbps": {"min": 2.0, "max": 16.0},
        "downlink_mbps": {"min": 2.0, "max": 16.0},
        "source_keys": {
            "latency": "Estimated Network Max Latency (unit: ms)",
            "uplink": "Uplink bit rate (traffic from one device towards the network) (mbit/s)",
            "downlink": "Downlink bit rate (traffic from the network towards one device) (mbit/s)",
        },
        "notes": "",
    }
    assert verify_accept(extraction, raw) == {"ok": True, "errors": []}


def test_verify_accept_passes_for_scalar_max_conversion():
    raw = {
        "Max End to End Latency (unit: ms)": 5.0,
        "Uplink bit rate (traffic from one device towards the network) (mbit/s)": [1.0, 4.0],
        "Downlink bit rate (traffic from the network towards one device) (mbit/s)": [1.0, 4.0],
    }
    extraction = {
        "verdict": "ACCEPT",
        "latency_ms": {"min": 2.5, "max": 5.0},
        "uplink_mbps": {"min": 1.0, "max": 4.0},
        "downlink_mbps": {"min": 1.0, "max": 4.0},
        "source_keys": {
            "latency": "Max End to End Latency (unit: ms)",
            "uplink": "Uplink bit rate (traffic from one device towards the network) (mbit/s)",
            "downlink": "Downlink bit rate (traffic from the network towards one device) (mbit/s)",
        },
        "notes": "scalar latency converted to [v*0.5, v]",
    }
    result = verify_accept(extraction, raw)
    assert result["ok"], result["errors"]


def test_verify_accept_passes_for_scalar_min_conversion():
    raw = {
        "Estimated Network Max Latency (unit: ms)": [1.0, 2.0],
        "Minimum Uplink bit rate (traffic from one device towards the network) (mbit/s)": 5.0,
        "Downlink bit rate (traffic from the network towards one device) (mbit/s)": [1.0, 4.0],
    }
    extraction = {
        "verdict": "ACCEPT",
        "latency_ms": {"min": 1.0, "max": 2.0},
        "uplink_mbps": {"min": 5.0, "max": 10.0},
        "downlink_mbps": {"min": 1.0, "max": 4.0},
        "source_keys": {
            "latency": "Estimated Network Max Latency (unit: ms)",
            "uplink": "Minimum Uplink bit rate (traffic from one device towards the network) (mbit/s)",
            "downlink": "Downlink bit rate (traffic from the network towards one device) (mbit/s)",
        },
        "notes": "scalar minimum uplink converted to [v, v*2]",
    }
    result = verify_accept(extraction, raw)
    assert result["ok"], result["errors"]


def test_verify_accept_fails_when_source_key_missing_from_raw():
    raw = {"Estimated Network Max Latency (unit: ms)": [1.0, 2.0]}
    extraction = {
        "verdict": "ACCEPT",
        "latency_ms": {"min": 1.0, "max": 2.0},
        "uplink_mbps": {"min": 1.0, "max": 4.0},
        "downlink_mbps": {"min": 1.0, "max": 4.0},
        "source_keys": {
            "latency": "Estimated Network Max Latency (unit: ms)",
            "uplink": "Uplink bit rate (does not exist) (mbit/s)",
            "downlink": "Downlink bit rate (does not exist) (mbit/s)",
        },
        "notes": "",
    }
    result = verify_accept(extraction, raw)
    assert not result["ok"]
    assert any("source key not in raw" in e for e in result["errors"])


def test_verify_accept_fails_when_value_does_not_reconcile():
    raw = {
        "Estimated Network Max Latency (unit: ms)": [10.0, 20.0],
        "Uplink bit rate (traffic from one device towards the network) (mbit/s)": [2.0, 16.0],
        "Downlink bit rate (traffic from the network towards one device) (mbit/s)": [2.0, 16.0],
    }
    extraction = {
        "verdict": "ACCEPT",
        "latency_ms": {"min": 100.0, "max": 200.0},
        "uplink_mbps": {"min": 2.0, "max": 16.0},
        "downlink_mbps": {"min": 2.0, "max": 16.0},
        "source_keys": {
            "latency": "Estimated Network Max Latency (unit: ms)",
            "uplink": "Uplink bit rate (traffic from one device towards the network) (mbit/s)",
            "downlink": "Downlink bit rate (traffic from the network towards one device) (mbit/s)",
        },
        "notes": "",
    }
    result = verify_accept(extraction, raw)
    assert not result["ok"]
    assert any("does not reconcile" in e for e in result["errors"])


@pytest.mark.parametrize(
    "field,value",
    [
        ("latency_ms", {"min": 5.0, "max": 5.0}),
        ("latency_ms", {"min": 0.0, "max": 1.0}),
        ("latency_ms", {"min": -1.0, "max": 5.0}),
        ("latency_ms", {"min": 5.0, "max": 100_000_000.0}),
        ("uplink_mbps", {"min": 1.0, "max": 200000.0}),
    ],
)
def test_verify_accept_fails_sanity_bounds(field, value):
    raw = {
        "Estimated Network Max Latency (unit: ms)": [10.0, 20.0],
        "Uplink bit rate (traffic from one device towards the network) (mbit/s)": [2.0, 16.0],
        "Downlink bit rate (traffic from the network towards one device) (mbit/s)": [2.0, 16.0],
    }
    extraction = {
        "verdict": "ACCEPT",
        "latency_ms": {"min": 10.0, "max": 20.0},
        "uplink_mbps": {"min": 2.0, "max": 16.0},
        "downlink_mbps": {"min": 2.0, "max": 16.0},
        "source_keys": {
            "latency": "Estimated Network Max Latency (unit: ms)",
            "uplink": "Uplink bit rate (traffic from one device towards the network) (mbit/s)",
            "downlink": "Downlink bit rate (traffic from the network towards one device) (mbit/s)",
        },
        "notes": "",
    }
    extraction[field] = value
    result = verify_accept(extraction, raw)
    assert not result["ok"]
    assert any("sanity" in e for e in result["errors"])


# ---------------- SUSPICIOUS_DROP detection ----------------


def test_scan_for_suspicious_drop_finds_unmatched_sla_key():
    raw = {
        "Use case name": "test",
        "Uplink bit rate (traffic from one device towards the network) (mbit/s)": [2.0, 16.0],
    }
    matches = scan_for_suspicious_drop(raw)
    assert matches == ["Uplink bit rate (traffic from one device towards the network) (mbit/s)"]


def test_scan_for_suspicious_drop_returns_empty_when_no_sla_keys():
    raw = {"Use case name": "test", "Customer name": "Alice"}
    assert scan_for_suspicious_drop(raw) == []
