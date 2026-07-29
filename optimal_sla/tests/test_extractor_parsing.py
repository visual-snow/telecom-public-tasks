"""Tests for parsing the LLM extractor's JSON response."""

from __future__ import annotations

from optimal_sla.pipeline.extractor import (
    parse_extractor_response,
)


def test_parses_valid_accept_response():
    raw = """{
        "verdict": "ACCEPT",
        "latency_ms": {"min": 10.0, "max": 20.0},
        "uplink_mbps": {"min": 2.0, "max": 16.0},
        "downlink_mbps": {"min": 2.0, "max": 16.0},
        "source_keys": {
            "latency": "Estimated Network Max Latency (unit: ms)",
            "uplink": "Uplink bit rate (traffic from one device towards the network) (mbit/s)",
            "downlink": "Downlink bit rate (traffic from the network towards one device) (mbit/s)"
        },
        "notes": ""
    }"""
    parsed = parse_extractor_response(raw)
    assert parsed["verdict"] == "ACCEPT"
    assert parsed["latency_ms"] == {"min": 10.0, "max": 20.0}
    assert parsed["parse_error"] is None


def test_parses_valid_drop_response():
    raw = '{"verdict": "DROP", "reason": "no latency field present"}'
    parsed = parse_extractor_response(raw)
    assert parsed["verdict"] == "DROP"
    assert parsed["reason"] == "no latency field present"
    assert parsed["parse_error"] is None


def test_strips_code_fences_around_json():
    raw = """```json
    {"verdict": "DROP", "reason": "test"}
    ```"""
    parsed = parse_extractor_response(raw)
    assert parsed["verdict"] == "DROP"
    assert parsed["parse_error"] is None


def test_strips_bare_code_fences():
    raw = """```
    {"verdict": "DROP", "reason": "test"}
    ```"""
    parsed = parse_extractor_response(raw)
    assert parsed["verdict"] == "DROP"
    assert parsed["parse_error"] is None


def test_returns_parse_error_on_invalid_json():
    parsed = parse_extractor_response("this is not json")
    assert parsed["verdict"] is None
    assert parsed["parse_error"] is not None
    assert "json" in parsed["parse_error"].lower()


def test_returns_parse_error_on_missing_verdict():
    parsed = parse_extractor_response('{"latency_ms": {"min": 1, "max": 2}}')
    assert parsed["verdict"] is None
    assert parsed["parse_error"] is not None
    assert "verdict" in parsed["parse_error"].lower()


def test_returns_parse_error_on_unknown_verdict():
    parsed = parse_extractor_response('{"verdict": "MAYBE"}')
    assert parsed["verdict"] is None
    assert parsed["parse_error"] is not None


def test_returns_parse_error_on_accept_missing_required_field():
    raw = '{"verdict": "ACCEPT", "latency_ms": {"min": 1, "max": 2}}'
    parsed = parse_extractor_response(raw)
    assert parsed["verdict"] is None
    assert parsed["parse_error"] is not None
    assert any(f in parsed["parse_error"] for f in ["uplink_mbps", "downlink_mbps", "source_keys"])
