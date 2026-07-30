"""Checks for the single deployment and measurement path."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from inspect_ai.solver import TaskState

from network_deployment import deployment, measurement
from network_deployment.deployment import DeploymentFailed
from network_deployment.state import EndToEndSubmission, Measurement


def _state() -> TaskState:
    return TaskState(
        model="test/mock",
        sample_id="sample",
        epoch=1,
        input="configure",
        messages=[],
        metadata={},
    )


@pytest.mark.asyncio
async def test_measure_network_uses_ping_and_directional_iperf(monkeypatch) -> None:
    class FakeUe:
        async def exec(self, command, timeout):
            if command[0] == "ping":
                return SimpleNamespace(
                    stdout=(
                        "3 packets transmitted, 3 received, 0% packet loss\n"
                        "rtt min/avg/max/mdev = 1.000/2.000/3.000/0.500 ms\n"
                    )
                )
            mbps = 20 if "--reverse" in command else 10
            key = "sum_received" if "--reverse" in command else "sum_sent"
            return SimpleNamespace(
                stdout=json.dumps(
                    {"end": {key: {"bits_per_second": mbps * 1_000_000}}}
                )
            )

    monkeypatch.setattr(measurement, "sandbox", lambda _: FakeUe())

    result = await measurement.measure_network(attempts=2)

    assert result.latency_ms == 2
    assert result.uplink_mbps == 10
    assert result.downlink_mbps == 20
    assert result.latency_pass_ratio == 1


@pytest.mark.asyncio
async def test_measure_network_fails_without_probe_results(monkeypatch) -> None:
    class BrokenUe:
        async def exec(self, command, timeout):
            raise TimeoutError

    monkeypatch.setattr(measurement, "sandbox", lambda _: BrokenUe())

    with pytest.raises(measurement.MeasurementError, match="ping"):
        await measurement.measure_network(attempts=1)


@pytest.mark.asyncio
async def test_deploy_and_measure_records_one_result(monkeypatch) -> None:
    state = _state()
    submission = state.store_as(EndToEndSubmission)
    measured = Measurement(
        latency_ms=2,
        uplink_mbps=10,
        downlink_mbps=20,
        jitter_ms=0.5,
        packet_loss_pct=0,
        latency_pass_ratio=1,
        uplink_pass_ratio=1,
        downlink_pass_ratio=1,
        latency_cov=0,
        uplink_cov=0,
        downlink_cov=0,
    )
    monkeypatch.setattr(deployment, "collect_compiled_configs", lambda *args: {})
    monkeypatch.setattr(deployment, "write_component_configs", AsyncMock())
    monkeypatch.setattr(deployment, "provision_subscriber", AsyncMock())
    monkeypatch.setattr(deployment, "configure_upf_dataplane", AsyncMock())
    monkeypatch.setattr(deployment, "wait_for_network_functions", AsyncMock())
    monkeypatch.setattr(deployment, "measure_network", AsyncMock(return_value=measured))

    await deployment.deploy_and_measure(state)

    assert submission.measurement == measured


@pytest.mark.asyncio
async def test_subscriber_provisioning_failure_is_not_silenced(monkeypatch) -> None:
    class FailedMongo:
        async def exec(self, command, timeout):
            return SimpleNamespace(success=False, stderr="write failed", stdout="")

    monkeypatch.setattr(deployment, "sandbox", lambda _: FailedMongo())

    with pytest.raises(DeploymentFailed, match="write failed"):
        await deployment.provision_subscriber(
            {
                "imsi": "999700000000001",
                "key": "0" * 32,
                "opc": "1" * 32,
                "five_qi": 9,
            }
        )
