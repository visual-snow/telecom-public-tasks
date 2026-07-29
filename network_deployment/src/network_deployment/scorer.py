"""Scorer for the end-to-end benchmark: empty sandbox → agent config → deploy → measure → EVi.

The scorer handles all post-agent work:
1. Compile agent configs to YAML
2. Write to containers via sandbox
3. Provision subscriber in MongoDB
4. Wait for NF health in dependency order
5. Set up base impairments (tbf + netem)
6. Measure baseline KPIs
7. Apply QoS simulation
8. Run official KPI measurement
9. Compute EVi score
"""

from __future__ import annotations

import json
import logging
from typing import Any

from inspect_ai.scorer import Score, Target, scorer
from inspect_ai.solver import TaskState

from network_deployment.config import ANSWER_TRUNCATE, BOUND_KEYS
from network_deployment.metrics import nanmean, nanstderr
from network_deployment.scoring import (
    compute_kpi_fit,
    format_ev_explanation,
)
from network_deployment.runtime import DeploymentFailed, deploy_and_measure
from network_deployment.sandbox.state import EndToEndSubmission
from network_deployment.tools.staged_config import (
    consistency_warnings,
    missing_components,
    structural_validation_errors,
)

logger = logging.getLogger(__name__)

SCORE_KEY_DT = "dt_ev_score"
COMPONENT_NAMES = ("nrf", "amf", "smf", "upf", "gnb", "ue", "subscriber")


# ── Scorer ───────────────────────────────────────────────────────────────────


def _failure_reason(sub: EndToEndSubmission) -> str | None:
    """Human-readable reason for measurement failure."""
    if not sub.submitted:
        return "Agent did not finalize configuration"
    if sub.deployment_error:
        return sub.deployment_error
    if (
        sub.measured_latency_ms is None
        or sub.measured_uplink_mbps is None
        or sub.measured_downlink_mbps is None
    ):
        return "Official KPI measurement did not complete"
    if sub.target_valid is None:
        return "Measurement target validation did not complete"
    if sub.target_valid is False:
        return "Measurement target resolved to UE-local address"
    if sub.ue_registered is None:
        return "UE registration check did not complete"
    if sub.ue_registered is False:
        return "UE not registered (uesimtun0 not up)"
    if sub.connectivity_ok is None:
        return "Basic ping connectivity check did not complete"
    if sub.connectivity_ok is False:
        return "Basic ping connectivity check failed"
    return None


def _config_diagnostics(sub: EndToEndSubmission) -> dict[str, Any]:
    """Build config diagnostic metadata for the score."""
    diag: dict[str, Any] = {}
    for name in COMPONENT_NAMES:
        cfg = getattr(sub, f"{name}_config", None)
        diag[f"configured_{name}"] = cfg is not None
    return diag


def _score_metadata(sub: EndToEndSubmission, **extra: Any) -> dict[str, Any]:
    """Build common score metadata."""
    failure_reason = (
        sub.deployment_failure_detail
        or sub.deployment_error
        or sub.environment_invalid_reason
    )
    return {
        "submission_reasoning": sub.reasoning,
        "auto_finalized": sub.auto_finalized,
        "deployment_error": sub.deployment_error,
        "deployment_failure_stage": sub.deployment_failure_stage,
        "deployment_failure_category": sub.deployment_failure_category,
        "deployment_failure_detail": sub.deployment_failure_detail,
        "deployment_failure_exception_type": sub.deployment_failure_exception_type,
        "failure_phase": sub.deployment_failure_stage,
        "failure_reason": failure_reason,
        "missing_components": sub.missing_components,
        "final_preflight_errors": sub.final_preflight_errors,
        "consistency_warning_count": sub.consistency_warning_count,
        "finalize_rejected_before_deployment": sub.finalize_rejected_before_deployment,
        "environment_invalid": sub.environment_invalid,
        "environment_invalid_reason": sub.environment_invalid_reason,
        "required_uplink_capacity_mbps": sub.required_uplink_capacity_mbps,
        "required_downlink_capacity_mbps": sub.required_downlink_capacity_mbps,
        "observed_uplink_capacity_mbps": sub.observed_uplink_capacity_mbps,
        "observed_downlink_capacity_mbps": sub.observed_downlink_capacity_mbps,
        "uplink_capacity_margin_mbps": sub.uplink_capacity_margin_mbps,
        "downlink_capacity_margin_mbps": sub.downlink_capacity_margin_mbps,
        "model_conditioned_capacity_valid": sub.model_conditioned_capacity_valid,
        "model_conditioned_capacity_reason": sub.model_conditioned_capacity_reason,
        "requested_ambr_ul_mbps": sub.requested_ambr_ul_mbps,
        "requested_ambr_dl_mbps": sub.requested_ambr_dl_mbps,
        "requested_gbr_ul_mbps": sub.requested_gbr_ul_mbps,
        "requested_gbr_dl_mbps": sub.requested_gbr_dl_mbps,
        "effective_shaping_ul_mbps": sub.effective_shaping_ul_mbps,
        "effective_shaping_dl_mbps": sub.effective_shaping_dl_mbps,
        "throughput_shaping_applied": sub.throughput_shaping_applied,
        "throughput_shaping_policy": sub.throughput_shaping_policy,
        **_config_diagnostics(sub),
        **extra,
    }


def _append_submission_reasoning(explanation: str, sub: EndToEndSubmission) -> str:
    """Include the agent's finalization reasoning in score output."""
    if not sub.reasoning:
        return explanation
    return f"{explanation}\nSubmission reasoning: {sub.reasoning}"


def _record_deployment_failure(
    submission: EndToEndSubmission,
    exc: DeploymentFailed,
) -> None:
    submission.deployment_error = str(exc) or "Network deployment failed"
    submission.deployment_failure_stage = exc.stage
    submission.deployment_failure_category = exc.category
    submission.deployment_failure_detail = exc.detail
    submission.deployment_failure_exception_type = exc.exception_type


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def _pass_ratio_factor(ratios: list[float | None]) -> float:
    """Average of present pass-ratios, clamped to [0, 1].

    Returns 0.0 (not 1.0) when no ratios are present: pass-ratio is a
    primary measurement output, so its absence means the official KPI
    pass did not produce reliability data — the scorer should not
    silently treat that as perfect stability.
    """
    present = [_clamp01(value) for value in ratios if value is not None]
    if not present:
        return 0.0
    return sum(present) / len(present)


def _loss_factor(packet_loss_pct: float | None) -> float:
    if packet_loss_pct is None:
        return 1.0
    return _clamp01(1.0 - packet_loss_pct / 100.0)


def _jitter_factor(jitter_ms: float | None, latency_max: float) -> float:
    if jitter_ms is None:
        return 1.0
    return 1.0 / (1.0 + max(0.0, jitter_ms) / latency_max)


def _cv_factor(cv_values: list[float | None]) -> float:
    present = [v for v in cv_values if v is not None]
    if not present:
        return 1.0
    return 1.0 / (1.0 + max(0.0, sum(present) / len(present)))


def _stability_factor(
    sub: EndToEndSubmission,
    bounds: dict[str, dict[str, float]],
) -> tuple[float, dict[str, float]]:
    pass_ratio_factor = _pass_ratio_factor(
        [sub.latency_pass_ratio, sub.uplink_pass_ratio, sub.downlink_pass_ratio]
    )
    loss_factor = _loss_factor(sub.measured_packet_loss_pct)
    latency_max = max(float(bounds[BOUND_KEYS[0]]["max"]), 1.0)
    jitter_factor = _jitter_factor(sub.measured_jitter_ms, latency_max)
    cv_factor = _cv_factor([sub.latency_cov, sub.uplink_cov, sub.downlink_cov])

    stability = _clamp01(pass_ratio_factor * loss_factor * jitter_factor * cv_factor)
    return stability, {
        "stability_factor": stability,
        "stability_pass_ratio_factor": pass_ratio_factor,
        "stability_loss_factor": loss_factor,
        "stability_jitter_factor": jitter_factor,
        "stability_cv_factor": cv_factor,
    }


@scorer(metrics={SCORE_KEY_DT: [nanmean(), nanstderr()]})
def end_to_end_scorer():
    """Score end-to-end submissions: deploy agent configs → boot → measure → EVi."""

    async def score(state: TaskState, target: Target) -> Score:
        submission = state.store_as(EndToEndSubmission)
        metadata = state.metadata or {}
        expected_qos = metadata.get("expected_qos")

        if not submission.submitted:
            return Score(
                value={SCORE_KEY_DT: 0.0},
                answer="[Not finalized]",
                explanation="Agent did not call finalize_config()",
                metadata=_score_metadata(
                    submission,
                    expected_qos=expected_qos,
                    outcome_bucket="agent_not_finalized",
                ),
            )

        structural_errors = structural_validation_errors(submission)
        if structural_errors:
            submission.missing_components = missing_components(submission)
            submission.final_preflight_errors = structural_errors
            submission.consistency_warning_count = len(consistency_warnings(submission))
            explanation = "Invalid network configuration: " + "; ".join(
                structural_errors
            )
            return Score(
                value={SCORE_KEY_DT: 0.0},
                answer="[Invalid config]",
                explanation=_append_submission_reasoning(explanation, submission),
                metadata=_score_metadata(
                    submission,
                    expected_qos=expected_qos,
                    outcome_bucket="invalid_config",
                    structural_valid=False,
                    structural_validation_errors=structural_errors,
                ),
            )

        # Deploy configs, boot network, measure — skip if measurements already present
        # (e.g. set by tests without a sandbox)
        needs_deploy = submission.measured_latency_ms is None
        if needs_deploy:
            try:
                await deploy_and_measure(state)
            except DeploymentFailed as exc:
                _record_deployment_failure(submission, exc)
                logger.exception("Deploy/measure failed")
                return Score(
                    value={SCORE_KEY_DT: 0.0},
                    answer="[Deploy failed]",
                    explanation=_append_submission_reasoning(
                        submission.deployment_error,
                        submission,
                    ),
                    metadata=_score_metadata(
                        submission,
                        expected_qos=expected_qos,
                        outcome_bucket="deploy_failed",
                        structural_valid=True,
                        structural_validation_errors=[],
                    ),
                )

        if submission.environment_invalid:
            reason = submission.environment_invalid_reason or "Environment invalid"
            return Score(
                value={SCORE_KEY_DT: float("nan")},
                answer="[Environment invalid]",
                explanation=_append_submission_reasoning(reason, submission),
                metadata=_score_metadata(
                    submission,
                    expected_qos=expected_qos,
                    outcome_bucket="environment_invalid",
                    structural_valid=True,
                    structural_validation_errors=[],
                ),
            )

        reason = _failure_reason(submission)
        if reason:
            return Score(
                value={SCORE_KEY_DT: 0.0},
                answer="[Network not functional]",
                explanation=_append_submission_reasoning(reason, submission),
                metadata=_score_metadata(
                    submission,
                    expected_qos=expected_qos,
                    outcome_bucket="network_not_functional",
                    structural_valid=True,
                    structural_validation_errors=[],
                ),
            )

        latency = submission.measured_latency_ms
        uplink = submission.measured_uplink_mbps
        downlink = submission.measured_downlink_mbps
        bounds = dict(metadata["bounds"])

        kpi_fit, param_scores = compute_kpi_fit(
            (latency, uplink, downlink), bounds,
        )
        stability_factor, stability_metadata = _stability_factor(submission, bounds)
        ev_score = kpi_fit * stability_factor

        explanation = format_ev_explanation(
            (latency, uplink, downlink), bounds, param_scores, value_format=".2f",
        )
        explanation = (
            f"{explanation}; KPI fit = {kpi_fit:.3f}; "
            f"stability = {stability_factor:.3f}"
        )
        explanation = _append_submission_reasoning(explanation, submission)

        answer = json.dumps({
            "latency_ms": latency,
            "uplink_mbps": uplink,
            "downlink_mbps": downlink,
        })

        return Score(
            value={SCORE_KEY_DT: ev_score},
            answer=answer[:ANSWER_TRUNCATE],
            explanation=explanation,
            metadata=_score_metadata(
                submission,
                expected_qos=expected_qos,
                outcome_bucket="scored_zero" if ev_score == 0.0 else "scored",
                structural_valid=True,
                structural_validation_errors=[],
                kpi_fit=kpi_fit,
                **stability_metadata,
                latency_score=param_scores.get(BOUND_KEYS[0]),
                uplink_score=param_scores.get(BOUND_KEYS[1]),
                downlink_score=param_scores.get(BOUND_KEYS[2]),
                measured_jitter_ms=submission.measured_jitter_ms,
                measured_packet_loss_pct=submission.measured_packet_loss_pct,
                latency_pass_ratio=submission.latency_pass_ratio,
                uplink_pass_ratio=submission.uplink_pass_ratio,
                downlink_pass_ratio=submission.downlink_pass_ratio,
                latency_cov=submission.latency_cov,
                uplink_cov=submission.uplink_cov,
                downlink_cov=submission.downlink_cov,
                qos_five_qi=submission.qos_five_qi,
                qos_simulation_delay_ms=submission.qos_simulation_delay_ms,
                qos_is_gbr=submission.qos_is_gbr,
                qos_simulation_applied=submission.qos_simulation_applied,
                qos_arp_factor=submission.qos_arp_factor,
            ),
        )

    return score
