"""The grader performs one live KPI pass through the hidden probe."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from inspect_ai.scorer import Target
from inspect_ai.solver import TaskState

from network_deployment import scorer as scorer_module
from network_deployment.scorer import (
    SCORE_KEY_DT,
    _parse_iperf,
    _parse_ping,
    compute_kpi_fit,
    end_to_end_scorer,
)

BOUNDS = {
    "latency_ms": {"min": 1.0, "max": 5.0},
    "uplink_mbps": {"min": 2.0, "max": 16.0},
    "downlink_mbps": {"min": 2.0, "max": 16.0},
}
TRAFFIC = {
    "uplink": {"rate_mbps": 16.0, "packet_bytes": 1200},
    "downlink": {"rate_mbps": 16.0, "packet_bytes": 250},
}


def _result(stdout: str = "", *, success: bool = True, stderr: str = ""):
    return SimpleNamespace(stdout=stdout, stderr=stderr, success=success)


def _state() -> TaskState:
    return TaskState(
        model="test/mock",
        sample_id="sample",
        epoch=1,
        input="configure",
        messages=[],
        metadata={"bounds": BOUNDS, "traffic": TRAFFIC, "expected_qos": {"five_qi": 80}},
    )


def test_latency_below_band_gets_evi_ramp_not_full_credit() -> None:
    bounds = {
        "latency_ms": {"min": 170.0, "max": 350.0},
        "uplink_mbps": {"min": 0.01, "max": 0.5},
        "downlink_mbps": {"min": 0.01, "max": 0.5},
    }

    total, scores = compute_kpi_fit((0.605, 0.0, 0.0), bounds)

    lat = 1 / (-(10 / 170.0) * 0.605 + 11)
    zero = 1 / 11
    assert scores["latency_ms"] == pytest.approx(lat)
    assert scores["uplink_mbps"] == pytest.approx(zero)
    assert scores["downlink_mbps"] == pytest.approx(zero)
    assert total == pytest.approx(0.75 * zero + 0.25 * (lat + 2 * zero) / 3)


def test_probe_parsers_and_kpi_fit() -> None:
    ping = "rtt min/avg/max/mdev = 1.100/3.250/8.000/0.500 ms"
    clean = json.dumps(
        {"end": {"sum": {"bits_per_second": 10_000_000, "lost_percent": 0}}}
    )
    lossy = json.dumps(
        {"end": {"sum": {"bits_per_second": 10_000_000, "lost_percent": 20}}}
    )

    assert _parse_ping(ping) == 3.25
    assert _parse_iperf(clean) == 10
    assert _parse_iperf(lossy) == pytest.approx(8)
    assert compute_kpi_fit((3, 10, 10), BOUNDS)[0] == 1


@pytest.mark.asyncio
async def test_missing_ready_marker_scores_zero(monkeypatch) -> None:
    workspace = SimpleNamespace(exec=AsyncMock(return_value=_result(success=False)))
    monkeypatch.setattr(scorer_module, "sandbox", lambda name=None: workspace)

    score = await end_to_end_scorer()(_state(), Target("target"))

    assert score.value[SCORE_KEY_DT] == 0
    assert score.answer == "[Not submitted]"


@pytest.mark.asyncio
async def test_one_live_measurement_is_scored(monkeypatch) -> None:
    workspace = SimpleNamespace(exec=AsyncMock(return_value=_result()))
    probe = SimpleNamespace(
        exec=AsyncMock(
            side_effect=[
                _result(),
                _result("rtt min/avg/max/mdev = 1.0/3.0/4.0/0.2 ms"),
                _result(
                    json.dumps(
                        {"end": {"sum": {"bits_per_second": 10_000_000, "lost_percent": 0}}}
                    )
                ),
                _result(
                    json.dumps(
                        {"end": {"sum": {"bits_per_second": 10_000_000, "lost_percent": 0}}}
                    )
                ),
            ]
        )
    )
    monkeypatch.setattr(
        scorer_module,
        "sandbox",
        lambda name=None: probe if name == "probe" else workspace,
    )

    score = await end_to_end_scorer()(_state(), Target("target"))

    assert score.value[SCORE_KEY_DT] == pytest.approx(1)
    assert score.metadata["outcome_bucket"] == "scored"
    assert probe.exec.await_count == 4


@pytest.mark.asyncio
async def test_probe_failure_scores_zero(monkeypatch) -> None:
    workspace = SimpleNamespace(exec=AsyncMock(return_value=_result()))
    probe = SimpleNamespace(exec=AsyncMock(return_value=_result(success=False, stderr="no UE")))
    monkeypatch.setattr(
        scorer_module,
        "sandbox",
        lambda name=None: probe if name == "probe" else workspace,
    )

    score = await end_to_end_scorer()(_state(), Target("target"))

    assert score.value[SCORE_KEY_DT] == 0
    assert score.answer == "[Network not functional]"
