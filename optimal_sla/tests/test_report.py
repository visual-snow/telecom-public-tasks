"""Test the build report markdown writer."""

from __future__ import annotations

from optimal_sla.pipeline.report import format_report


def test_report_contains_top_line_counts_and_review_sections():
    rows = [
        {
            "orange_id": "1",
            "verdict": "ACCEPT",
            "latency_ms": {"min": 1.0, "max": 2.0},
            "uplink_mbps": {"min": 1.0, "max": 4.0},
            "downlink_mbps": {"min": 1.0, "max": 4.0},
            "source_keys": {
                "latency": "Estimated Network Max Latency (unit: ms)",
                "uplink": "Uplink bit rate (traffic from one device towards the network) (mbit/s)",
                "downlink": "Downlink bit rate (traffic from the network towards one device) (mbit/s)",
            },
            "notes": "",
            "verifier": {"ok": True, "errors": []},
            "suspicious_keys": [],
        },
        {
            "orange_id": "2",
            "verdict": "ACCEPT",
            "latency_ms": {"min": 1.0, "max": 200.0},
            "uplink_mbps": {"min": 1.0, "max": 4.0},
            "downlink_mbps": {"min": 1.0, "max": 4.0},
            "source_keys": {
                "latency": "Estimated Network Max Latency (unit: ms)",
                "uplink": "Uplink bit rate (traffic from one device towards the network) (mbit/s)",
                "downlink": "Downlink bit rate (traffic from the network towards one device) (mbit/s)",
            },
            "notes": "",
            "verifier": {"ok": False, "errors": ["latency_ms does not reconcile"]},
            "suspicious_keys": [],
        },
        {
            "orange_id": "3",
            "verdict": "DROP",
            "reason": "no latency field present",
            "verifier": {"ok": True, "errors": []},
            "suspicious_keys": ["Uplink bit rate (traffic from one device towards the network) (mbit/s)"],
        },
        {
            "orange_id": "4",
            "verdict": "DROP",
            "reason": "no uplink field present",
            "verifier": {"ok": True, "errors": []},
            "suspicious_keys": [],
        },
    ]
    out = format_report(rows, total=4)
    assert "accepted: 2/4" in out
    assert "dropped: 2/4" in out
    assert "verify_fail: 1" in out
    assert "suspicious_drop: 1" in out
    assert "## VERIFY_FAIL" in out
    assert "## SUSPICIOUS_DROP" in out
    assert "orange_id" in out
    assert "| 1 |" in out
