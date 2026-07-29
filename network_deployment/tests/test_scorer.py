"""Tests for the network_deployment scorer with short bound keys."""

from __future__ import annotations

import asyncio
import importlib
import math
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from inspect_ai.scorer import Target
from inspect_ai.solver import TaskState

from network_deployment.scorer import (
    SCORE_KEY_DT,
    end_to_end_scorer,
)
from network_deployment.scoring import (
    compute_kpi_fit,
    compute_parameter_score,
    format_ev_explanation,
)
from network_deployment.runtime.network import NfHealth
from network_deployment.sandbox.state import EndToEndSubmission

scorer_module = importlib.import_module("network_deployment.scorer")
runtime_module = importlib.import_module("network_deployment.runtime")
network_module = importlib.import_module("network_deployment.runtime.network")
shape_module = importlib.import_module("network_deployment.runtime.shape")
measure_module = importlib.import_module("network_deployment.runtime.measure")


SAMPLE_BOUNDS = {
    "latency_ms": {"min": 1.0, "max": 5.0},
    "uplink_mbps": {"min": 2.0, "max": 16.0},
    "downlink_mbps": {"min": 2.0, "max": 16.0},
}

_SAMPLE_METADATA = {
    "family": "network_deployment",
    "domain": "test",
    "difficulty": "easy",
    "purpose": "unit test",
    "bottleneck": "none",
    "relevant_specs": ["TS 23.501"],
    "bounds": SAMPLE_BOUNDS,
    "expected_qos": {
        "five_qi": 80,
        "service_type": "URLLC",
        "rationale": "unit test",
    },
}


def _make_state() -> TaskState:
    return TaskState(
        model="test/mock",
        sample_id="sample",
        epoch=1,
        input="build a low-latency network",
        messages=[],
        metadata=_SAMPLE_METADATA,
    )


def _set_complete_configs(submission: EndToEndSubmission) -> None:
    submission.nrf_config = {"plmn_mcc": "999", "plmn_mnc": "70", "sbi_port": 7777}
    submission.amf_config = {
        "plmn_mcc": "999",
        "plmn_mnc": "70",
        "tac": 1,
        "supported_snssai": [{"sst": 1, "sd": "000001"}],
        "integrity_order": ["NIA2", "NIA1", "NIA0"],
        "ciphering_order": ["NEA0", "NEA1", "NEA2"],
    }
    submission.smf_config = {
        "dnn": "internet",
        "subnet": "10.45.0.0/16",
        "snssai": [{"sst": 1, "sd": "000001"}],
    }
    submission.upf_config = {"dnn": "internet", "subnet": "10.45.0.0/16"}
    submission.gnb_config = {
        "plmn_mcc": "999",
        "plmn_mnc": "70",
        "tac": 1,
        "snssai": [{"sst": 1, "sd": "000001"}],
    }
    submission.ue_config = {
        "imsi": "999700000000001",
        "key": "465B5CE8B199B49FAA5F0A2EE238A6BC",
        "opc": "E8ED289DEBA952E4283B54E88E6183CA",
        "plmn_mcc": "999",
        "plmn_mnc": "70",
        "snssai": [{"sst": 1, "sd": "000001"}],
        "dnn": "internet",
    }
    submission.subscriber_config = {
        "imsi": "999700000000001",
        "key": "465B5CE8B199B49FAA5F0A2EE238A6BC",
        "opc": "E8ED289DEBA952E4283B54E88E6183CA",
        "five_qi": 9,
        "arp_priority": 9,
        "ambr_ul_mbps": 1.0,
        "ambr_dl_mbps": 1.0,
        "sst": 1,
        "sd": "000001",
        "dnn": "internet",
    }


class TestComputeParameterScore:
    @pytest.mark.parametrize(
        ("x", "a", "b", "expected"),
        [
            pytest.param(5.0, 1.0, 10.0, 1.0, id="within_bounds"),
            pytest.param(1.0, 1.0, 10.0, 1.0, id="at_lower_bound"),
            pytest.param(10.0, 1.0, 10.0, 1.0, id="at_upper_bound"),
            pytest.param(20.0, 1.0, 10.0, 0.5, id="above_upper"),
            pytest.param(-1.0, 1.0, 10.0, 0.0, id="negative"),
        ],
    )
    def test_score(self, x: float, a: float, b: float, expected: float) -> None:
        assert compute_parameter_score(x, a, b) == pytest.approx(expected, abs=0.01)


class TestComputeEvScoreSla:
    def test_perfect_score_within_bounds(self) -> None:
        bounds = {
            "latency_ms": {"min": 1.0, "max": 5.0},
            "uplink_mbps": {"min": 2.0, "max": 16.0},
            "downlink_mbps": {"min": 2.0, "max": 16.0},
        }
        ev, params = compute_kpi_fit((3.0, 10.0, 10.0), bounds)
        assert ev == pytest.approx(1.0)
        assert params["latency_ms"] == pytest.approx(1.0)
        assert params["uplink_mbps"] == pytest.approx(1.0)
        assert params["downlink_mbps"] == pytest.approx(1.0)

    def test_latency_below_min_is_full_credit(self) -> None:
        bounds = {
            "latency_ms": {"min": 5.0, "max": 10.0},
            "uplink_mbps": {"min": 1.0, "max": 10.0},
            "downlink_mbps": {"min": 1.0, "max": 10.0},
        }
        ev, params = compute_kpi_fit((2.0, 5.0, 5.0), bounds)
        assert params["latency_ms"] == pytest.approx(1.0)

    def test_uplink_above_max_is_penalized(self) -> None:
        bounds = {
            "latency_ms": {"min": 1.0, "max": 5.0},
            "uplink_mbps": {"min": 1.0, "max": 10.0},
            "downlink_mbps": {"min": 1.0, "max": 10.0},
        }
        ev, params = compute_kpi_fit((3.0, 20.0, 5.0), bounds)
        assert params["uplink_mbps"] == pytest.approx(0.5)
        assert ev == pytest.approx(0.75 * 0.5 + 0.25 * ((1.0 + 0.5 + 1.0) / 3))

    def test_uplink_below_min_is_penalized(self) -> None:
        bounds = {
            "latency_ms": {"min": 1.0, "max": 5.0},
            "uplink_mbps": {"min": 2.0, "max": 16.0},
            "downlink_mbps": {"min": 2.0, "max": 16.0},
        }
        ev, params = compute_kpi_fit((3.0, 1.0, 10.0), bounds)
        assert params["uplink_mbps"] < 1.0
        assert ev == pytest.approx(
            0.75 * params["uplink_mbps"]
            + 0.25 * sum(params.values()) / len(params)
        )


class TestFormatEvExplanation:
    def test_format(self) -> None:
        bounds = {
            "latency_ms": {"min": 1.0, "max": 5.0},
            "uplink_mbps": {"min": 2.0, "max": 16.0},
            "downlink_mbps": {"min": 2.0, "max": 16.0},
        }
        param_scores = {
            "latency_ms": 1.0,
            "uplink_mbps": 0.5,
            "downlink_mbps": 0.8,
        }
        result = format_ev_explanation(
            (3.0, 8.0, 12.0), bounds, param_scores, value_format=".2f"
        )
        assert "Latency: 3.00" in result
        assert "Uplink: 8.00" in result
        assert "Downlink: 12.00" in result


class TestEndToEndScorer:
    @pytest.mark.asyncio
    async def test_requires_explicit_submission_flag(self) -> None:
        state = _make_state()
        submission = state.store_as(EndToEndSubmission)
        submission.reasoning = "Configured all network components."

        with patch(
            "network_deployment.scorer.deploy_and_measure",
            new=AsyncMock(),
        ):
            score = await end_to_end_scorer()(state, Target("target"))

        assert score.answer == "[Not finalized]"
        assert score.explanation == "Agent did not call finalize_config()"
        assert score.metadata["outcome_bucket"] == "agent_not_finalized"

    @pytest.mark.asyncio
    async def test_complete_component_configuration_still_requires_finalize(self) -> None:
        state = _make_state()
        submission = state.store_as(EndToEndSubmission)
        _set_complete_configs(submission)

        deploy = AsyncMock()
        with patch(
            "network_deployment.scorer.deploy_and_measure",
            new=deploy,
        ):
            score = await end_to_end_scorer()(state, Target("target"))

        assert score.answer == "[Not finalized]"
        assert score.value[SCORE_KEY_DT] == 0.0
        assert score.metadata["auto_finalized"] is False
        assert score.metadata["outcome_bucket"] == "agent_not_finalized"
        assert submission.submitted is False
        deploy.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_missing_component_config_is_rejected_before_deploy(self) -> None:
        state = _make_state()
        submission = state.store_as(EndToEndSubmission)
        _set_complete_configs(submission)
        submission.subscriber_config = None
        submission.submitted = True

        deploy = AsyncMock()
        with patch(
            "network_deployment.scorer.deploy_and_measure",
            new=deploy,
        ):
            score = await end_to_end_scorer()(state, Target("target"))

        assert score.answer == "[Invalid config]"
        assert score.value[SCORE_KEY_DT] == 0.0
        assert "Missing subscriber config" in score.explanation
        assert score.metadata["structural_valid"] is False
        assert score.metadata["outcome_bucket"] == "invalid_config"
        assert "Missing subscriber config" in score.metadata["structural_validation_errors"]
        deploy.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_score_metadata_includes_preflight_evidence_fields(self) -> None:
        state = _make_state()
        submission = state.store_as(EndToEndSubmission)
        _set_complete_configs(submission)
        submission.subscriber_config = None
        submission.submitted = True

        with patch(
            "network_deployment.scorer.deploy_and_measure",
            new=AsyncMock(),
        ):
            score = await end_to_end_scorer()(state, Target("target"))

        assert score.metadata["missing_components"] == ["subscriber"]
        assert "Missing subscriber config" in score.metadata["final_preflight_errors"]
        assert score.metadata["consistency_warning_count"] == 0
        assert score.metadata["finalize_rejected_before_deployment"] is False

    @pytest.mark.parametrize(
        ("mutate", "expected_reason"),
        [
            pytest.param(
                lambda sub: sub.gnb_config.__setitem__("plmn_mcc", "998"),
                "PLMN mismatch",
                id="plmn",
            ),
            pytest.param(
                lambda sub: sub.gnb_config.__setitem__("tac", 2),
                "TAC mismatch",
                id="tac",
            ),
            pytest.param(
                lambda sub: sub.smf_config.__setitem__(
                    "snssai", [{"sst": 2, "sd": "000001"}]
                ),
                "S-NSSAI mismatch",
                id="snssai",
            ),
            pytest.param(
                lambda sub: sub.ue_config.__setitem__("dnn", "video"),
                "DNN mismatch",
                id="dnn",
            ),
            pytest.param(
                lambda sub: sub.upf_config.__setitem__("subnet", "10.46.0.0/16"),
                "subnet mismatch",
                id="subnet",
            ),
            pytest.param(
                lambda sub: sub.subscriber_config.__setitem__(
                    "imsi", "999700000000002"
                ),
                "subscriber identity mismatch",
                id="identity",
            ),
        ],
    )
    @pytest.mark.asyncio
    async def test_structural_mismatches_are_rejected_before_deploy(
        self, mutate, expected_reason: str
    ) -> None:
        state = _make_state()
        submission = state.store_as(EndToEndSubmission)
        _set_complete_configs(submission)
        submission.submitted = True
        mutate(submission)

        deploy = AsyncMock()
        with patch(
            "network_deployment.scorer.deploy_and_measure",
            new=deploy,
        ):
            score = await end_to_end_scorer()(state, Target("target"))

        assert score.answer == "[Invalid config]"
        assert score.value[SCORE_KEY_DT] == 0.0
        assert expected_reason in score.explanation
        assert any(
            expected_reason in reason
            for reason in score.metadata["structural_validation_errors"]
        )
        deploy.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_zero_scores_expected_deploy_failures(self) -> None:
        state = _make_state()
        submission = state.store_as(EndToEndSubmission)
        _set_complete_configs(submission)
        submission.reasoning = "Configured all network components."
        submission.submitted = True

        with patch.object(
            scorer_module,
            "deploy_and_measure",
            new=AsyncMock(side_effect=scorer_module.DeploymentFailed(
                "sandbox offline",
                stage="network_boot",
                category="nf_health_failed",
                detail="NRF did not start",
                exception_type="RuntimeError",
            )),
        ):
            score = await end_to_end_scorer()(state, Target("target"))

        assert score.answer == "[Deploy failed]"
        assert score.value[SCORE_KEY_DT] == 0.0
        assert "sandbox offline" in score.metadata["deployment_error"]
        assert score.metadata["outcome_bucket"] == "deploy_failed"
        assert score.metadata["deployment_failure_stage"] == "network_boot"
        assert score.metadata["deployment_failure_category"] == "nf_health_failed"
        assert score.metadata["deployment_failure_detail"] == "NRF did not start"
        assert score.metadata["deployment_failure_exception_type"] == "RuntimeError"

    @pytest.mark.asyncio
    async def test_reports_environment_invalid_capacity_without_model_zero(self) -> None:
        state = _make_state()
        submission = state.store_as(EndToEndSubmission)
        _set_complete_configs(submission)
        submission.reasoning = "Configured all network components."
        submission.submitted = True

        async def mark_environment_invalid(_state: TaskState) -> None:
            sub = _state.store_as(EndToEndSubmission)
            sub.environment_invalid = True
            sub.environment_invalid_reason = "uplink capacity below sample lower bound"
            sub.required_uplink_capacity_mbps = 20.0
            sub.observed_uplink_capacity_mbps = 10.0
            sub.uplink_capacity_margin_mbps = -10.0
            sub.deployment_error = sub.environment_invalid_reason

        with patch(
            "network_deployment.scorer.deploy_and_measure",
            new=AsyncMock(side_effect=mark_environment_invalid),
        ):
            score = await end_to_end_scorer()(state, Target("target"))

        assert score.answer == "[Environment invalid]"
        assert math.isnan(score.value[SCORE_KEY_DT])
        assert score.metadata["outcome_bucket"] == "environment_invalid"
        assert score.metadata["environment_invalid"] is True
        assert (
            score.metadata["environment_invalid_reason"]
            == "uplink capacity below sample lower bound"
        )
        assert score.metadata["required_uplink_capacity_mbps"] == pytest.approx(20.0)
        assert score.metadata["observed_uplink_capacity_mbps"] == pytest.approx(10.0)
        assert score.metadata["uplink_capacity_margin_mbps"] == pytest.approx(-10.0)

    @pytest.mark.asyncio
    async def test_propagates_unexpected_deploy_errors(self) -> None:
        state = _make_state()
        submission = state.store_as(EndToEndSubmission)
        _set_complete_configs(submission)
        submission.reasoning = "Configured all network components."
        submission.submitted = True

        with patch(
            "network_deployment.scorer.deploy_and_measure",
            new=AsyncMock(side_effect=AssertionError("unexpected bug")),
        ):
            with pytest.raises(AssertionError, match="unexpected bug"):
                await end_to_end_scorer()(state, Target("target"))

    @pytest.mark.asyncio
    async def test_includes_submission_reasoning_in_score_output(self) -> None:
        state = _make_state()
        submission = state.store_as(EndToEndSubmission)
        _set_complete_configs(submission)
        submission.reasoning = "Configured the subscriber for low latency."
        submission.submitted = True
        submission.measured_latency_ms = 3.0
        submission.measured_uplink_mbps = 10.0
        submission.measured_downlink_mbps = 10.0
        submission.target_valid = True
        submission.ue_registered = True
        submission.connectivity_ok = True

        score = await end_to_end_scorer()(state, Target("target"))

        assert score.metadata["submission_reasoning"] == submission.reasoning
        assert score.metadata["expected_qos"] == _SAMPLE_METADATA["expected_qos"]
        assert (
            "Submission reasoning: Configured the subscriber for low latency."
            in score.explanation
        )

    @pytest.mark.asyncio
    async def test_missing_pass_ratios_zero_out_stability_not_inflate_it(self) -> None:
        """Missing pass-ratios zero stability instead of inflating it.

        Absence of reliability data is treated as failure of the measurement,
        not as perfect reliability.
        """
        state = _make_state()
        submission = state.store_as(EndToEndSubmission)
        _set_complete_configs(submission)
        submission.submitted = True
        submission.measured_latency_ms = 3.0
        submission.measured_uplink_mbps = 10.0
        submission.measured_downlink_mbps = 10.0
        submission.target_valid = True
        submission.ue_registered = True
        submission.connectivity_ok = True

        score = await end_to_end_scorer()(state, Target("target"))

        assert score.metadata["kpi_fit"] == pytest.approx(1.0)
        assert score.metadata["stability_pass_ratio_factor"] == 0.0
        assert score.value[SCORE_KEY_DT] == 0.0

    @pytest.mark.asyncio
    async def test_environment_invalid_score_is_nan_for_aggregation_skip(self) -> None:
        """Environment-invalid samples score NaN.

        The nan-aware metrics skip them in aggregation rather than counting
        them as zeros.
        """
        state = _make_state()
        submission = state.store_as(EndToEndSubmission)
        _set_complete_configs(submission)
        submission.reasoning = "Configured."
        submission.submitted = True

        async def mark_invalid(_state: TaskState) -> None:
            sub = _state.store_as(EndToEndSubmission)
            sub.environment_invalid = True
            sub.environment_invalid_reason = "uplink capacity below sample lower bound"

        with patch(
            "network_deployment.scorer.deploy_and_measure",
            new=AsyncMock(side_effect=mark_invalid),
        ):
            score = await end_to_end_scorer()(state, Target("target"))

        assert math.isnan(score.value[SCORE_KEY_DT])
        assert score.metadata["outcome_bucket"] == "environment_invalid"

    @pytest.mark.asyncio
    async def test_stability_fields_reduce_otherwise_perfect_kpi_score(self) -> None:
        state = _make_state()
        submission = state.store_as(EndToEndSubmission)
        _set_complete_configs(submission)
        submission.submitted = True
        submission.measured_latency_ms = 3.0
        submission.measured_uplink_mbps = 10.0
        submission.measured_downlink_mbps = 10.0
        submission.measured_jitter_ms = 5.0
        submission.measured_packet_loss_pct = 10.0
        submission.latency_pass_ratio = 1.0
        submission.uplink_pass_ratio = 0.5
        submission.downlink_pass_ratio = 1.0
        submission.latency_cov = 0.0
        submission.uplink_cov = 0.5
        submission.downlink_cov = 0.0
        submission.target_valid = True
        submission.ue_registered = True
        submission.connectivity_ok = True

        score = await end_to_end_scorer()(state, Target("target"))

        assert score.metadata["kpi_fit"] == pytest.approx(1.0)
        assert 0.0 <= score.metadata["stability_factor"] < 1.0
        assert score.metadata["outcome_bucket"] in {"scored", "scored_zero"}
        assert score.value[SCORE_KEY_DT] == pytest.approx(
            score.metadata["kpi_fit"] * score.metadata["stability_factor"]
        )

    @pytest.mark.asyncio
    async def test_deploy_setup_applies_qos_for_configured_subscriber_imsi(self) -> None:
        state = _make_state()
        submission = state.store_as(EndToEndSubmission)
        submission.subscriber_config = {
            "imsi": "208010000000001",
            "key": "8baf473f2f8fd09487cccccccccccccc",
            "opc": "8e27b6af0e692e750f32667a3b14605d",
            "five_qi": 80,
            "arp_priority": 1,
            "ambr_ul_mbps": 10,
            "ambr_dl_mbps": 10,
            "sst": 3,
            "sd": "000001",
            "dnn": "telesurgery",
        }

        qos_result = SimpleNamespace(
            five_qi=80,
            delay_ms=2.5,
            is_gbr=True,
            arp_factor=0.85,
            contention_factor=1.0,
            has_gbr_rates=True,
        )
        apply_qos = AsyncMock(return_value=qos_result)

        with (
            patch.object(network_module, "write_component_configs", new=AsyncMock()),
            patch.object(network_module, "provision_subscriber", new=AsyncMock()),
            patch.object(network_module, "configure_upf_dataplane", new=AsyncMock()),
            patch.object(
                network_module,
                "wait_for_network_functions",
                new=AsyncMock(return_value=NfHealth(ok=True)),
            ),
            patch.object(shape_module, "apply_baseline_impairments", new=AsyncMock()),
            patch.object(asyncio, "sleep", new=AsyncMock()),
            patch.object(
                measure_module,
                "read_baseline",
                new=AsyncMock(return_value=SimpleNamespace(
                    latency_ms=1.0,
                    uplink_mbps=100.0,
                    downlink_mbps=100.0,
                )),
            ),
            patch.object(shape_module, "apply_qos_shaping", new=apply_qos),
        ):
            await runtime_module.deploy_and_setup(state)

        apply_qos.assert_awaited_once_with("208010000000001")
