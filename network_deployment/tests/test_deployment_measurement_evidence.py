"""Tests for deployment calibration evidence and repeated measurement metadata."""

from __future__ import annotations

import asyncio
import importlib
from unittest.mock import AsyncMock, patch

import pytest
from inspect_ai.solver import TaskState

from network_deployment.runtime.network import DeploymentFailed, NfHealth
from network_deployment.sandbox.baseline import BaselineResult
from network_deployment.sandbox.measurement import (
    MeasurementResult,
    RepeatedSampleResult,
)
from network_deployment.sandbox.state import EndToEndSubmission

runtime_module = importlib.import_module("network_deployment.runtime")
network_module = importlib.import_module("network_deployment.runtime.network")
shape_module = importlib.import_module("network_deployment.runtime.shape")
measure_module = importlib.import_module("network_deployment.runtime.measure")
baseline_module = importlib.import_module("network_deployment.sandbox.baseline")
measurement_module = importlib.import_module("network_deployment.sandbox.measurement")


def _make_state() -> TaskState:
    return TaskState(
        model="test/mock",
        sample_id="sample",
        epoch=1,
        input="build a network",
        messages=[],
        metadata={
            "family": "network_deployment",
            "domain": "test",
            "difficulty": "easy",
            "purpose": "unit test",
            "bottleneck": "none",
            "relevant_specs": ["TS 23.501"],
            "bounds": {
                "latency_ms": {"min": 1.0, "max": 5.0},
                "uplink_mbps": {"min": 20.0, "max": 50.0},
                "downlink_mbps": {"min": 15.0, "max": 60.0},
            },
        },
    )


@pytest.mark.asyncio
async def test_deploy_setup_records_model_conditioned_capacity_but_continues_to_qos() -> None:
    state = _make_state()
    apply_qos = AsyncMock(return_value=type(
        "QoSResult",
        (),
        {
            "five_qi": 9,
            "delay_ms": 75.0,
            "is_gbr": False,
            "arp_factor": 1.0,
            "contention_factor": 1.0,
            "has_gbr_rates": False,
            "requested_ambr_ul_mbps": 1.0,
            "requested_ambr_dl_mbps": 1.0,
            "requested_gbr_ul_mbps": None,
            "requested_gbr_dl_mbps": None,
            "effective_shaping_ul_mbps": 1.0,
            "effective_shaping_dl_mbps": 1.0,
            "throughput_shaping_applied": True,
            "throughput_shaping_policy": "test policy",
        },
    )())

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
            new=AsyncMock(
                return_value=BaselineResult(
                    latency_ms=1.0,
                    uplink_mbps=19.0,
                    downlink_mbps=25.0,
                )
            ),
        ),
        patch.object(shape_module, "apply_qos_shaping", new=apply_qos),
    ):
        baseline = await runtime_module.deploy_and_setup(state)

    submission = state.store_as(EndToEndSubmission)
    assert baseline is not None
    assert submission.environment_invalid is False
    assert submission.environment_invalid_reason is None
    assert submission.deployment_error is None
    assert submission.model_conditioned_capacity_valid is False
    assert "uplink" in (submission.model_conditioned_capacity_reason or "")
    assert submission.required_uplink_capacity_mbps == pytest.approx(20.0)
    assert submission.required_downlink_capacity_mbps == pytest.approx(15.0)
    assert submission.observed_uplink_capacity_mbps == pytest.approx(19.0)
    assert submission.observed_downlink_capacity_mbps == pytest.approx(25.0)
    assert submission.uplink_capacity_margin_mbps == pytest.approx(-1.0)
    assert submission.downlink_capacity_margin_mbps == pytest.approx(10.0)
    apply_qos.assert_awaited_once()


@pytest.mark.asyncio
async def test_deploy_setup_records_pdu_gate_failure_metadata() -> None:
    state = _make_state()

    with (
        patch.object(network_module, "write_component_configs", new=AsyncMock()),
        patch.object(network_module, "provision_subscriber", new=AsyncMock()),
        patch.object(network_module, "configure_upf_dataplane", new=AsyncMock()),
        patch.object(
            network_module,
            "wait_for_network_functions",
            new=AsyncMock(return_value=NfHealth(
                ok=False,
                failure_reason="UE PDU session not established within 120s",
                failure_stage="pdu_session_gate",
                failure_category="pdu_timeout",
                failure_detail="uesimtun0 missing",
            )),
        ),
    ):
        baseline = await runtime_module.deploy_and_setup(state)

    submission = state.store_as(EndToEndSubmission)
    assert baseline is None
    assert submission.deployment_error == "UE PDU session not established within 120s"
    assert submission.deployment_failure_stage == "pdu_session_gate"
    assert submission.deployment_failure_category == "pdu_timeout"
    assert submission.deployment_failure_detail == "uesimtun0 missing"


@pytest.mark.asyncio
async def test_read_baseline_reports_ping_failure_stage() -> None:
    with (
        patch.object(baseline_module, "measure_ping_rtt", new=AsyncMock(
            side_effect=RuntimeError("Ping failed: no response")
        )),
        patch.object(baseline_module, "measure_iperf3_throughput", new=AsyncMock()),
    ):
        with pytest.raises(DeploymentFailed) as exc_info:
            await measure_module.read_baseline()

    assert exc_info.value.stage == "baseline_ping"
    assert exc_info.value.category == "ping_failed"
    assert exc_info.value.detail == "Ping failed: no response"
    assert exc_info.value.exception_type == "RuntimeError"


@pytest.mark.asyncio
async def test_read_baseline_reports_ping_timeout_category() -> None:
    with (
        patch.object(baseline_module, "measure_ping_rtt", new=AsyncMock(
            side_effect=TimeoutError("ping timed out")
        )),
        patch.object(baseline_module, "measure_iperf3_throughput", new=AsyncMock()),
    ):
        with pytest.raises(DeploymentFailed) as exc_info:
            await measure_module.read_baseline()

    assert exc_info.value.stage == "baseline_ping"
    assert exc_info.value.category == "ping_timeout"
    assert exc_info.value.detail == "ping timed out"


@pytest.mark.asyncio
async def test_read_baseline_reports_downlink_iperf_failure_stage() -> None:
    async def fake_iperf(*_args: object, direction: str, **_kwargs: object) -> float:
        if direction == "downlink":
            raise TimeoutError("downlink iperf timed out")
        return 42.0

    with (
        patch.object(baseline_module, "measure_ping_rtt", new=AsyncMock(return_value=1.5)),
        patch.object(baseline_module, "measure_iperf3_throughput", new=fake_iperf),
    ):
        with pytest.raises(DeploymentFailed) as exc_info:
            await measure_module.read_baseline()

    assert exc_info.value.stage == "baseline_iperf_downlink"
    assert exc_info.value.category == "iperf_timeout"
    assert exc_info.value.detail == "downlink iperf timed out"


@pytest.mark.asyncio
async def test_read_baseline_reports_uplink_iperf_failure_stage() -> None:
    async def fake_iperf(*_args: object, direction: str, **_kwargs: object) -> float:
        if direction == "uplink":
            raise RuntimeError("iperf3 failed: connection refused")
        return 42.0

    with (
        patch.object(baseline_module, "measure_ping_rtt", new=AsyncMock(return_value=1.5)),
        patch.object(baseline_module, "measure_iperf3_throughput", new=fake_iperf),
    ):
        with pytest.raises(DeploymentFailed) as exc_info:
            await measure_module.read_baseline()

    assert exc_info.value.stage == "baseline_iperf_uplink"
    assert exc_info.value.category == "iperf_failed"
    assert exc_info.value.detail == "iperf3 failed: connection refused"


@pytest.mark.asyncio
async def test_capture_official_reports_pdu_gate_failure_stage(monkeypatch) -> None:
    monkeypatch.setattr(
        measurement_module,
        "wait_for_pdu_session",
        AsyncMock(side_effect=TimeoutError("official PDU wait timed out")),
    )

    with pytest.raises(DeploymentFailed) as exc_info:
        await measure_module.capture_official(
            BaselineResult(latency_ms=1.0, uplink_mbps=50.0, downlink_mbps=50.0)
        )

    assert exc_info.value.stage == "official_pdu_gate"
    assert exc_info.value.category == "pdu_timeout"
    assert exc_info.value.detail == "official PDU wait timed out"


@pytest.mark.asyncio
async def test_measure_official_retains_repeated_samples_and_attempts(monkeypatch) -> None:
    ping_attempts = [{"attempt": 1, "ok": True, "avg_ms": 11.0}]
    uplink_attempts = [{"attempt": 1, "ok": True, "mbps": 21.0}]
    downlink_attempts = [{"attempt": 1, "ok": True, "mbps": 31.0}]
    ping_summary = RepeatedSampleResult(
        attempts=2,
        successes=2,
        pass_count=2,
        pass_ratio=1.0,
        mean_value=12.0,
        coefficient_of_variation=0.08,
        samples=[11.0, 13.0],
        metadata={
            "attempts": ping_attempts,
            "jitter_mean_ms": 0.5,
            "loss_mean_pct": 0.0,
        },
    )
    uplink_summary = RepeatedSampleResult(
        attempts=2,
        successes=2,
        pass_count=2,
        pass_ratio=1.0,
        mean_value=22.0,
        coefficient_of_variation=0.03,
        samples=[21.0, 23.0],
        metadata={"attempts": uplink_attempts},
    )
    downlink_summary = RepeatedSampleResult(
        attempts=2,
        successes=2,
        pass_count=2,
        pass_ratio=1.0,
        mean_value=32.0,
        coefficient_of_variation=0.04,
        samples=[31.0, 33.0],
        metadata={"attempts": downlink_attempts},
    )

    async def fake_iperf_samples(*, direction: str, **_kwargs: object) -> RepeatedSampleResult:
        return downlink_summary if direction == "downlink" else uplink_summary

    monkeypatch.setattr(measurement_module, "wait_for_pdu_session", AsyncMock(return_value="10.45.0.2"))
    monkeypatch.setattr(
        measurement_module,
        "validate_non_local_target",
        AsyncMock(return_value=(True, "", {})),
    )
    monkeypatch.setattr(
        measurement_module,
        "check_ue_registered",
        AsyncMock(return_value=(True, "registered")),
    )
    monkeypatch.setattr(
        measurement_module,
        "check_connectivity",
        AsyncMock(return_value=(True, "connected")),
    )
    monkeypatch.setattr(
        measurement_module,
        "_run_ping_samples",
        AsyncMock(return_value=ping_summary),
    )
    monkeypatch.setattr(measurement_module, "_run_iperf_samples", fake_iperf_samples)

    measured = await measurement_module.measure_official(
        BaselineResult(latency_ms=10.0, uplink_mbps=100.0, downlink_mbps=100.0),
        attempts=2,
    )

    assert measured.latency_samples_ms == [11.0, 13.0]
    assert measured.uplink_samples_mbps == [21.0, 23.0]
    assert measured.downlink_samples_mbps == [31.0, 33.0]
    assert measured.latency_attempts == ping_attempts
    assert measured.uplink_attempts == uplink_attempts
    assert measured.downlink_attempts == downlink_attempts


@pytest.mark.asyncio
async def test_run_official_measurement_copies_repeated_probe_evidence() -> None:
    state = _make_state()
    measured = MeasurementResult(
        latency_ms=2.0,
        uplink_mbps=21.0,
        downlink_mbps=31.0,
        raw_latency_ms=12.0,
        raw_uplink_mbps=21.0,
        raw_downlink_mbps=31.0,
        latency_samples_ms=[11.0, 13.0],
        uplink_samples_mbps=[21.0, 23.0],
        downlink_samples_mbps=[31.0, 33.0],
        latency_attempts=[{"attempt": 1, "ok": True, "avg_ms": 11.0}],
        uplink_attempts=[{"attempt": 1, "ok": True, "mbps": 21.0}],
        downlink_attempts=[{"attempt": 1, "ok": True, "mbps": 31.0}],
    )

    with patch.object(measure_module, "capture_official", new=AsyncMock(return_value=measured)):
        await runtime_module.run_official_measurement(
            state,
            BaselineResult(latency_ms=10.0, uplink_mbps=100.0, downlink_mbps=100.0),
        )

    submission = state.store_as(EndToEndSubmission)
    assert submission.latency_probe_samples_ms == [11.0, 13.0]
    assert submission.uplink_probe_samples_mbps == [21.0, 23.0]
    assert submission.downlink_probe_samples_mbps == [31.0, 33.0]
    assert submission.latency_probe_attempts == [{"attempt": 1, "ok": True, "avg_ms": 11.0}]
    assert submission.uplink_probe_attempts == [{"attempt": 1, "ok": True, "mbps": 21.0}]
    assert submission.downlink_probe_attempts == [{"attempt": 1, "ok": True, "mbps": 31.0}]
