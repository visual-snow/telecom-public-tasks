"""Task state for the network optimisation evaluations.

`EndToEndSubmission` carries every value that flows between solver phases:
agent-provided component configs, baseline measurements, environment
calibration evidence, official KPI measurements, repeated-sample stability
metrics, and QoS simulation results. It lives in the sandbox layer because it
is task state, not a tool — tools read and write it; the runtime mutates it
during deployment; the scorer consumes it.
"""

from __future__ import annotations

from typing import Any

from inspect_ai.util import StoreModel
from pydantic import Field


class EndToEndSubmission(StoreModel):
    """Stores end-to-end evaluation state across solver phases."""

    # Agent-provided configurations (empty-sandbox mode)
    nrf_config: dict[str, Any] | None = None
    amf_config: dict[str, Any] | None = None
    smf_config: dict[str, Any] | None = None
    upf_config: dict[str, Any] | None = None
    gnb_config: dict[str, Any] | None = None
    ue_config: dict[str, Any] | None = None
    subscriber_config: dict[str, Any] | None = None

    # Baseline measurements
    baseline_latency_ms: float | None = None
    baseline_uplink_mbps: float | None = None
    baseline_downlink_mbps: float | None = None
    environment_invalid: bool = False
    environment_invalid_reason: str | None = None
    required_uplink_capacity_mbps: float | None = None
    required_downlink_capacity_mbps: float | None = None
    observed_uplink_capacity_mbps: float | None = None
    observed_downlink_capacity_mbps: float | None = None
    uplink_capacity_margin_mbps: float | None = None
    downlink_capacity_margin_mbps: float | None = None
    model_conditioned_capacity_valid: bool | None = None
    model_conditioned_capacity_reason: str | None = None

    # Official measurements
    measured_latency_ms: float | None = None
    measured_uplink_mbps: float | None = None
    measured_downlink_mbps: float | None = None

    # Extended KPIs
    measured_jitter_ms: float | None = None
    measured_packet_loss_pct: float | None = None

    # Reliability metrics (from repeated sampling)
    latency_pass_ratio: float | None = None
    uplink_pass_ratio: float | None = None
    downlink_pass_ratio: float | None = None
    latency_cov: float | None = None
    uplink_cov: float | None = None
    downlink_cov: float | None = None
    latency_probe_samples_ms: list[float] | None = None
    uplink_probe_samples_mbps: list[float] | None = None
    downlink_probe_samples_mbps: list[float] | None = None
    latency_probe_attempts: list[dict[str, Any]] | None = None
    uplink_probe_attempts: list[dict[str, Any]] | None = None
    downlink_probe_attempts: list[dict[str, Any]] | None = None

    # Structural checks
    ue_registered: bool | None = None
    connectivity_ok: bool | None = None
    target_valid: bool | None = None

    # Agent output
    submitted: bool = False
    reasoning: str | None = None
    auto_finalized: bool = False
    missing_components: list[str] = Field(default_factory=list)
    final_preflight_errors: list[str] = Field(default_factory=list)
    consistency_warning_count: int = 0
    finalize_rejected_before_deployment: bool = False
    deployment_error: str | None = None
    deployment_failure_stage: str | None = None
    deployment_failure_category: str | None = None
    deployment_failure_detail: str | None = None
    deployment_failure_exception_type: str | None = None

    # QoS simulation results
    qos_five_qi: int | None = None
    qos_simulation_delay_ms: float | None = None
    qos_is_gbr: bool | None = None
    qos_simulation_applied: bool = False
    qos_arp_factor: float | None = None
    qos_contention_factor: float | None = None
    qos_has_gbr_rates: bool | None = None
    requested_ambr_ul_mbps: float | None = None
    requested_ambr_dl_mbps: float | None = None
    requested_gbr_ul_mbps: float | None = None
    requested_gbr_dl_mbps: float | None = None
    effective_shaping_ul_mbps: float | None = None
    effective_shaping_dl_mbps: float | None = None
    throughput_shaping_applied: bool = False
    throughput_shaping_policy: str | None = None


def mbps_to_unit(mbps: float) -> tuple[int, int]:
    """Convert Mbps to (value, unit) for Open5GS AMBR encoding.

    Unit encoding: 0=bps, 1=Kbps, 2=Mbps, 3=Gbps.
    Picks the largest unit where value >= 1.
    """
    gbps = mbps / 1000
    if gbps >= 1 and gbps == int(gbps):
        return int(gbps), 3
    if mbps >= 1:
        return int(mbps) if mbps == int(mbps) else round(mbps, 2), 2
    kbps = mbps * 1000
    if kbps >= 1:
        return int(kbps) if kbps == int(kbps) else round(kbps, 2), 1
    bps = mbps * 1_000_000
    return int(bps) if bps == int(bps) else round(bps, 2), 0
