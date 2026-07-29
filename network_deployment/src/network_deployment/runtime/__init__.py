"""End-to-end deployment orchestration for the network optimisation evals.

`deploy_and_measure(state)` is the only function the scorer needs. It runs a
single linear pipeline:

  1. compile and write the agent's NF configs into each sandbox
  2. provision the subscriber in MongoDB and bring up the UPF data plane
  3. wait for the NFs to become healthy in dependency order
  4. let the data plane settle, then apply baseline backhaul impairments
  5. measure baseline latency + UL/DL — abort if the host cannot meet bounds
  6. apply per-flow QoS shaping derived from the agent's 5QI / ARP / GBR
  7. capture the official repeated-sample KPI pass

The submission StoreModel is mutated only in this file; every other module
returns typed results and the orchestrator routes those values into the
submission via the small `_record_*` helpers below.
"""

from __future__ import annotations

import asyncio
import logging

from inspect_ai.solver import TaskState

from network_deployment.config import DATA_PLANE_CONVERGENCE_S
from network_deployment.runtime import measure, network, shape
from network_deployment.runtime.network import DeploymentFailed
from network_deployment.sandbox.baseline import BaselineResult
from network_deployment.sandbox.measurement import RepeatedSampleResult
from network_deployment.sandbox.qos_simulation import SimulationResult
from network_deployment.sandbox.state import EndToEndSubmission

__all__ = ["DeploymentFailed", "deploy_and_measure"]

logger = logging.getLogger(__name__)


# ── Submission recording ──────────────────────────────────────────────────────
# Every assignment to the EndToEndSubmission lives in this section. Each
# `_record_*` function copies one phase result into the StoreModel so the
# scorer can read fields back out.


def _record_baseline(submission: EndToEndSubmission, baseline: BaselineResult) -> None:
    submission.baseline_latency_ms = baseline.latency_ms
    submission.baseline_uplink_mbps = baseline.uplink_mbps
    submission.baseline_downlink_mbps = baseline.downlink_mbps


def _record_capacity(submission: EndToEndSubmission, capacity: measure.CapacityCheck) -> None:
    submission.required_uplink_capacity_mbps = capacity.required_ul
    submission.required_downlink_capacity_mbps = capacity.required_dl
    submission.observed_uplink_capacity_mbps = capacity.observed_ul
    submission.observed_downlink_capacity_mbps = capacity.observed_dl
    submission.uplink_capacity_margin_mbps = capacity.uplink_margin
    submission.downlink_capacity_margin_mbps = capacity.downlink_margin
    submission.model_conditioned_capacity_valid = capacity.is_valid
    submission.model_conditioned_capacity_reason = capacity.reason


def _record_failure(
    submission: EndToEndSubmission,
    *,
    reason: str | None,
    stage: str | None,
    category: str | None,
    detail: str | None,
    exception_type: str | None = None,
) -> None:
    submission.deployment_error = reason
    submission.deployment_failure_stage = stage
    submission.deployment_failure_category = category
    submission.deployment_failure_detail = detail
    submission.deployment_failure_exception_type = exception_type


def _record_qos(submission: EndToEndSubmission, sim: SimulationResult) -> None:
    submission.qos_five_qi = sim.five_qi
    submission.qos_simulation_delay_ms = sim.delay_ms
    submission.qos_is_gbr = sim.is_gbr
    submission.qos_simulation_applied = True
    submission.qos_arp_factor = sim.arp_factor
    submission.qos_contention_factor = sim.contention_factor
    submission.qos_has_gbr_rates = sim.has_gbr_rates
    submission.requested_ambr_ul_mbps = getattr(sim, "requested_ambr_ul_mbps", None)
    submission.requested_ambr_dl_mbps = getattr(sim, "requested_ambr_dl_mbps", None)
    submission.requested_gbr_ul_mbps = getattr(sim, "requested_gbr_ul_mbps", None)
    submission.requested_gbr_dl_mbps = getattr(sim, "requested_gbr_dl_mbps", None)
    submission.effective_shaping_ul_mbps = getattr(sim, "effective_shaping_ul_mbps", None)
    submission.effective_shaping_dl_mbps = getattr(sim, "effective_shaping_dl_mbps", None)
    submission.throughput_shaping_applied = bool(
        getattr(sim, "throughput_shaping_applied", False)
    )
    submission.throughput_shaping_policy = getattr(sim, "throughput_shaping_policy", None)


def _record_official(submission: EndToEndSubmission, measured: RepeatedSampleResult) -> None:
    submission.measured_latency_ms = measured.latency_ms
    submission.measured_uplink_mbps = measured.uplink_mbps
    submission.measured_downlink_mbps = measured.downlink_mbps
    submission.measured_jitter_ms = measured.jitter_ms
    submission.measured_packet_loss_pct = measured.packet_loss_pct
    submission.latency_pass_ratio = measured.latency_pass_ratio
    submission.uplink_pass_ratio = measured.uplink_pass_ratio
    submission.downlink_pass_ratio = measured.downlink_pass_ratio
    submission.latency_cov = measured.latency_cov
    submission.uplink_cov = measured.uplink_cov
    submission.downlink_cov = measured.downlink_cov
    submission.latency_probe_samples_ms = list(getattr(measured, "latency_samples_ms", []))
    submission.uplink_probe_samples_mbps = list(getattr(measured, "uplink_samples_mbps", []))
    submission.downlink_probe_samples_mbps = list(getattr(measured, "downlink_samples_mbps", []))
    submission.latency_probe_attempts = list(getattr(measured, "latency_attempts", []))
    submission.uplink_probe_attempts = list(getattr(measured, "uplink_attempts", []))
    submission.downlink_probe_attempts = list(getattr(measured, "downlink_attempts", []))
    submission.ue_registered = measured.ue_registered
    submission.connectivity_ok = measured.connectivity_ok
    submission.target_valid = measured.target_valid


# ── Orchestrators ─────────────────────────────────────────────────────────────


async def deploy_and_setup(state: TaskState) -> BaselineResult | None:
    """Deploy agent configs, boot NFs, baseline, and apply QoS shaping.

    Returns the baseline measurement on success or None when the deployment
    failed in a way that should zero-score the run.
    """
    submission = state.store_as(EndToEndSubmission)

    yaml_by_nf = network.collect_compiled_configs(
        nrf=submission.nrf_config,
        amf=submission.amf_config,
        smf=submission.smf_config,
        upf=submission.upf_config,
        gnb=submission.gnb_config,
        ue=submission.ue_config,
    )
    await network.write_component_configs(yaml_by_nf)

    if submission.subscriber_config:
        await network.provision_subscriber(submission.subscriber_config)

    if submission.upf_config:
        await network.configure_upf_dataplane(submission.upf_config)

    health = await network.wait_for_network_functions()
    if not health.ok:
        _record_failure(
            submission,
            reason=health.failure_reason,
            stage=health.failure_stage,
            category=health.failure_category,
            detail=health.failure_detail,
            exception_type=health.failure_exception_type,
        )
        logger.error("%s — aborting measurement", health.failure_reason)
        return None

    logger.info("Waiting %.0fs for data plane convergence...", DATA_PLANE_CONVERGENCE_S)
    await asyncio.sleep(DATA_PLANE_CONVERGENCE_S)

    await shape.apply_baseline_impairments()

    baseline = await measure.read_baseline()
    _record_baseline(submission, baseline)

    capacity = measure.check_capacity(state, baseline)
    _record_capacity(submission, capacity)
    if not capacity.is_valid:
        logger.warning(
            "%s — continuing because this baseline is model-conditioned",
            capacity.reason,
        )

    subscriber_imsi = (submission.subscriber_config or {}).get("imsi")
    sim_result = await shape.apply_qos_shaping(subscriber_imsi)
    _record_qos(submission, sim_result)

    return baseline


async def run_official_measurement(state: TaskState, baseline: BaselineResult) -> None:
    """Capture the official repeated-sample KPI pass and store it on the submission."""
    submission = state.store_as(EndToEndSubmission)
    measured = await measure.capture_official(baseline)
    _record_official(submission, measured)


async def deploy_and_measure(state: TaskState) -> None:
    """Full pipeline: deploy → setup → measure. Bails out on deployment failure."""
    baseline = await deploy_and_setup(state)
    if baseline is None:
        return
    await run_official_measurement(state, baseline)
