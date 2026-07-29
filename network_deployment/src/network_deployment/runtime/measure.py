"""Measurement orchestration: read baseline, validate capacity, capture official KPIs."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from inspect_ai.solver import TaskState

from network_deployment.runtime.network import DeploymentFailed
from network_deployment.sandbox.baseline import BaselineResult, measure_baseline
from network_deployment.sandbox.measurement import (
    RepeatedSampleResult,
    measure_official,
)

logger = logging.getLogger(__name__)

_EXPECTED_DEPLOY_ERRORS = (OSError, RuntimeError, TimeoutError)


@dataclass(frozen=True, slots=True)
class CapacityCheck:
    """Verdict on whether the host can deliver the sample's lower throughput bound."""

    required_ul: float | None
    required_dl: float | None
    observed_ul: float
    observed_dl: float
    uplink_margin: float | None
    downlink_margin: float | None
    is_valid: bool
    reason: str | None


# ── Pure helpers ──────────────────────────────────────────────────────────────


def _as_mapping(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if hasattr(value, "model_dump"):
        dumped = value.model_dump()
        return dumped if isinstance(dumped, dict) else {}
    return {}


def _lower_throughput_bound(metadata: dict[str, Any], dimension: str) -> float | None:
    bound = _as_mapping(_as_mapping(metadata.get("bounds")).get(dimension))
    raw = bound.get("min")
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _capacity_failure_reasons(
    required_ul: float | None,
    required_dl: float | None,
    baseline: BaselineResult,
) -> list[str]:
    reasons: list[str] = []
    if required_ul is not None and baseline.uplink_mbps < required_ul:
        reasons.append(
            f"uplink observed {baseline.uplink_mbps:.2f}Mbps "
            f"< required {required_ul:.2f}Mbps"
        )
    if required_dl is not None and baseline.downlink_mbps < required_dl:
        reasons.append(
            f"downlink observed {baseline.downlink_mbps:.2f}Mbps "
            f"< required {required_dl:.2f}Mbps"
        )
    return reasons


def check_capacity(state: TaskState, baseline: BaselineResult) -> CapacityCheck:
    """Compare baseline against the sample's lower throughput bounds."""
    metadata = _as_mapping(getattr(state, "metadata", {}))
    required_ul = _lower_throughput_bound(metadata, "uplink_mbps")
    required_dl = _lower_throughput_bound(metadata, "downlink_mbps")
    failure_reasons = _capacity_failure_reasons(required_ul, required_dl, baseline)

    uplink_margin = (
        baseline.uplink_mbps - required_ul if required_ul is not None else None
    )
    downlink_margin = (
        baseline.downlink_mbps - required_dl if required_dl is not None else None
    )

    if not failure_reasons:
        return CapacityCheck(
            required_ul=required_ul,
            required_dl=required_dl,
            observed_ul=baseline.uplink_mbps,
            observed_dl=baseline.downlink_mbps,
            uplink_margin=uplink_margin,
            downlink_margin=downlink_margin,
            is_valid=True,
            reason=None,
        )

    reason = "Baseline capacity below sample lower throughput bound: " + "; ".join(failure_reasons)
    return CapacityCheck(
        required_ul=required_ul,
        required_dl=required_dl,
        observed_ul=baseline.uplink_mbps,
        observed_dl=baseline.downlink_mbps,
        uplink_margin=uplink_margin,
        downlink_margin=downlink_margin,
        is_valid=False,
        reason=reason,
    )


# ── Side-effect stages ────────────────────────────────────────────────────────


async def read_baseline() -> BaselineResult:
    """Take a single ping + iperf3 baseline sample."""
    try:
        baseline = await measure_baseline(pdu_already_verified=True)
    except DeploymentFailed:
        raise
    except _EXPECTED_DEPLOY_ERRORS as exc:
        raise DeploymentFailed.from_exception(
            "baseline measurement failed",
            exc,
            stage="baseline_measurement",
            category="baseline_probe_failed",
        ) from exc
    logger.info(
        "Baseline: latency=%.2fms, UL=%.2fMbps, DL=%.2fMbps",
        baseline.latency_ms,
        baseline.uplink_mbps,
        baseline.downlink_mbps,
    )
    return baseline


async def capture_official(baseline: BaselineResult) -> RepeatedSampleResult:
    """Run the official repeated-sample KPI pass anchored on the baseline."""
    try:
        measured = await measure_official(baseline)
    except DeploymentFailed:
        raise
    except _EXPECTED_DEPLOY_ERRORS as exc:
        raise DeploymentFailed.from_exception(
            "official KPI measurement failed",
            exc,
            stage="official_measurement",
            category="official_probe_failed",
        ) from exc
    logger.info(
        "Official: latency=%.2fms, UL=%.2fMbps, DL=%.2fMbps",
        measured.latency_ms,
        measured.uplink_mbps,
        measured.downlink_mbps,
    )
    return measured
