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


def _result(stdout: str = "", *, success: bool = True, stderr: str = ""):
    return SimpleNamespace(stdout=stdout, stderr=stderr, success=success)


def _state() -> TaskState:
    return TaskState(
        model="test/mock",
        sample_id="sample",
        epoch=1,
        input="configure",
        messages=[],
        metadata={"bounds": BOUNDS, "expected_qos": {"five_qi": 80}},
    )


def test_probe_parsers_and_kpi_fit() -> None:
    ping = "rtt min/avg/max/mdev = 1.100/3.250/8.000/0.500 ms"
    iperf = json.dumps({"end": {"sum_sent": {"bits_per_second": 10_000_000}}})

    assert _parse_ping(ping) == 3.25
    assert _parse_iperf(iperf, "sum_sent") == 10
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
                    json.dumps({"end": {"sum_sent": {"bits_per_second": 10_000_000}}})
                ),
                _result(
                    json.dumps(
                        {"end": {"sum_received": {"bits_per_second": 10_000_000}}}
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
