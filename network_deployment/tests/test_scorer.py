"""Scoring primitives and end-to-end scorer gates."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from inspect_ai.scorer import Target
from inspect_ai.solver import TaskState

from network_deployment import scorer as scorer_module
from network_deployment.deployment import DeploymentFailed
from network_deployment.scorer import SCORE_KEY_DT, end_to_end_scorer
from network_deployment.scoring import compute_kpi_fit, compute_parameter_score
from network_deployment.state import EndToEndSubmission, Measurement

BOUNDS = {
    "latency_ms": {"min": 1.0, "max": 5.0},
    "uplink_mbps": {"min": 2.0, "max": 16.0},
    "downlink_mbps": {"min": 2.0, "max": 16.0},
}


def _state() -> TaskState:
    return TaskState(
        model="test/mock",
        sample_id="sample",
        epoch=1,
        input="configure",
        messages=[],
        metadata={"bounds": BOUNDS, "expected_qos": {"five_qi": 80}},
    )


def _complete(submission: EndToEndSubmission) -> None:
    snssai = [{"sst": 1, "sd": "000001"}]
    identity = {
        "imsi": "999700000000001",
        "key": "465B5CE8B199B49FAA5F0A2EE238A6BC",
        "opc": "E8ED289DEBA952E4283B54E88E6183CA",
    }
    submission.nrf_config = {"plmn_mcc": "999", "plmn_mnc": "70"}
    submission.amf_config = {
        "plmn_mcc": "999",
        "plmn_mnc": "70",
        "tac": 1,
        "supported_snssai": snssai,
    }
    submission.smf_config = {
        "dnn": "internet",
        "subnet": "10.45.0.0/16",
        "snssai": snssai,
    }
    submission.upf_config = {"dnn": "internet", "subnet": "10.45.0.0/16"}
    submission.gnb_config = {
        "plmn_mcc": "999",
        "plmn_mnc": "70",
        "tac": 1,
        "snssai": snssai,
    }
    submission.ue_config = {
        **identity,
        "plmn_mcc": "999",
        "plmn_mnc": "70",
        "snssai": snssai,
        "dnn": "internet",
    }
    submission.subscriber_config = {
        **identity,
        "five_qi": 9,
        "arp_priority": 9,
        "ambr_ul_mbps": 10,
        "ambr_dl_mbps": 10,
        "sst": 1,
        "sd": "000001",
        "dnn": "internet",
    }


@pytest.mark.parametrize(
    ("value", "expected"),
    [(5, 1), (20, 0.5), (-1, 0)],
)
def test_parameter_score(value: float, expected: float) -> None:
    assert compute_parameter_score(value, 1, 10) == pytest.approx(expected)


def test_kpi_fit_rewards_values_inside_bounds() -> None:
    value, parameters = compute_kpi_fit((3, 10, 10), BOUNDS)
    assert value == 1
    assert set(parameters) == set(BOUNDS)


@pytest.mark.asyncio
async def test_unfinalized_submission_scores_zero() -> None:
    score = await end_to_end_scorer()(_state(), Target("target"))
    assert score.value[SCORE_KEY_DT] == 0
    assert score.answer == "[Not finalized]"


@pytest.mark.asyncio
async def test_invalid_submission_does_not_deploy(monkeypatch) -> None:
    state = _state()
    state.store_as(EndToEndSubmission).submitted = True
    deploy = AsyncMock()
    monkeypatch.setattr(scorer_module, "deploy_and_measure", deploy)

    score = await end_to_end_scorer()(state, Target("target"))

    assert score.answer == "[Invalid config]"
    deploy.assert_not_awaited()


@pytest.mark.asyncio
async def test_deployment_failure_scores_zero(monkeypatch) -> None:
    state = _state()
    submission = state.store_as(EndToEndSubmission)
    _complete(submission)
    submission.submitted = True
    monkeypatch.setattr(
        scorer_module,
        "deploy_and_measure",
        AsyncMock(side_effect=DeploymentFailed("NRF did not start", stage="network_boot")),
    )

    score = await end_to_end_scorer()(state, Target("target"))

    assert score.answer == "[Deploy failed]"
    assert score.metadata["deployment_failure_stage"] == "network_boot"


@pytest.mark.asyncio
async def test_live_measurement_is_scored() -> None:
    state = _state()
    submission = state.store_as(EndToEndSubmission)
    _complete(submission)
    submission.submitted = True
    submission.measurement = Measurement(
        latency_ms=3,
        uplink_mbps=10,
        downlink_mbps=10,
        jitter_ms=0,
        packet_loss_pct=0,
        latency_pass_ratio=1,
        uplink_pass_ratio=1,
        downlink_pass_ratio=1,
        latency_cov=0,
        uplink_cov=0,
        downlink_cov=0,
    )

    score = await end_to_end_scorer()(state, Target("target"))

    assert score.value[SCORE_KEY_DT] == pytest.approx(1)
    assert score.metadata["outcome_bucket"] == "scored"
