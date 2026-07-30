"""Deploy completed submissions and score their live network measurements."""

from __future__ import annotations

import json
import logging
from typing import Any

from inspect_ai.scorer import Score, Target, mean, scorer, stderr
from inspect_ai.solver import TaskState

from network_deployment.config import BOUND_KEYS
from network_deployment.deployment import DeploymentFailed, deploy_and_measure
from network_deployment.scoring import compute_kpi_fit, format_ev_explanation
from network_deployment.state import EndToEndSubmission, Measurement
from network_deployment.validation import (
    COMPONENT_NAMES,
    structural_validation_errors,
)

logger = logging.getLogger(__name__)

SCORE_KEY_DT = "dt_ev_score"


def _metadata(submission: EndToEndSubmission, **extra: Any) -> dict[str, Any]:
    return {
        "submission_reasoning": submission.reasoning,
        "deployment_error": submission.deployment_error,
        "deployment_failure_stage": submission.deployment_failure_stage,
        **{
            f"configured_{name}": getattr(submission, f"{name}_config") is not None
            for name in COMPONENT_NAMES
        },
        **extra,
    }


def _with_reasoning(explanation: str, submission: EndToEndSubmission) -> str:
    if submission.reasoning:
        return f"{explanation}\nSubmission reasoning: {submission.reasoning}"
    return explanation


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


def _stability(
    measurement: Measurement,
    bounds: dict[str, dict[str, float]],
) -> tuple[float, dict[str, float]]:
    pass_ratio = sum(
        (
            measurement.latency_pass_ratio,
            measurement.uplink_pass_ratio,
            measurement.downlink_pass_ratio,
        )
    ) / 3
    loss = _clamp(1.0 - measurement.packet_loss_pct / 100)
    latency_max = max(float(bounds[BOUND_KEYS[0]]["max"]), 1.0)
    jitter = 1 / (1 + max(0.0, measurement.jitter_ms) / latency_max)
    cov = 1 / (
        1
        + max(
            0.0,
            (
                measurement.latency_cov
                + measurement.uplink_cov
                + measurement.downlink_cov
            )
            / 3,
        )
    )
    value = _clamp(pass_ratio * loss * jitter * cov)
    return value, {
        "stability_factor": value,
        "stability_pass_ratio_factor": pass_ratio,
        "stability_loss_factor": loss,
        "stability_jitter_factor": jitter,
        "stability_cv_factor": cov,
    }


@scorer(metrics={SCORE_KEY_DT: [mean(), stderr()]})
def end_to_end_scorer():
    """Score a complete configuration against its requested KPI bounds."""

    async def score(state: TaskState, target: Target) -> Score:
        submission = state.store_as(EndToEndSubmission)
        expected_qos = (state.metadata or {}).get("expected_qos")

        if not submission.submitted:
            return Score(
                value={SCORE_KEY_DT: 0.0},
                answer="[Not finalized]",
                explanation="Agent did not call finalize_config()",
                metadata=_metadata(
                    submission,
                    expected_qos=expected_qos,
                    outcome_bucket="agent_not_finalized",
                ),
            )

        errors = structural_validation_errors(submission)
        if errors:
            explanation = "Invalid network configuration: " + "; ".join(errors)
            return Score(
                value={SCORE_KEY_DT: 0.0},
                answer="[Invalid config]",
                explanation=_with_reasoning(explanation, submission),
                metadata=_metadata(
                    submission,
                    expected_qos=expected_qos,
                    outcome_bucket="invalid_config",
                    structural_valid=False,
                    structural_validation_errors=errors,
                ),
            )

        if submission.measurement is None:
            try:
                await deploy_and_measure(state)
            except DeploymentFailed as exc:
                submission.deployment_error = str(exc)
                submission.deployment_failure_stage = exc.stage
                logger.exception("Deploy/measure failed")
                return Score(
                    value={SCORE_KEY_DT: 0.0},
                    answer="[Deploy failed]",
                    explanation=_with_reasoning(str(exc), submission),
                    metadata=_metadata(
                        submission,
                        expected_qos=expected_qos,
                        outcome_bucket="deploy_failed",
                        structural_valid=True,
                        structural_validation_errors=[],
                    ),
                )

        measurement = submission.measurement
        if measurement is None:
            return Score(
                value={SCORE_KEY_DT: 0.0},
                answer="[Network not functional]",
                explanation=_with_reasoning(
                    "Live network measurement did not complete",
                    submission,
                ),
                metadata=_metadata(
                    submission,
                    expected_qos=expected_qos,
                    outcome_bucket="network_not_functional",
                ),
            )

        bounds = dict((state.metadata or {})["bounds"])
        values = (
            measurement.latency_ms,
            measurement.uplink_mbps,
            measurement.downlink_mbps,
        )
        kpi_fit, parameter_scores = compute_kpi_fit(values, bounds)
        stability, stability_metadata = _stability(measurement, bounds)
        value = kpi_fit * stability
        explanation = format_ev_explanation(
            values,
            bounds,
            parameter_scores,
            value_format=".2f",
        )
        explanation = _with_reasoning(
            f"{explanation}; KPI fit = {kpi_fit:.3f}; stability = {stability:.3f}",
            submission,
        )
        return Score(
            value={SCORE_KEY_DT: value},
            answer=json.dumps(
                {
                    "latency_ms": measurement.latency_ms,
                    "uplink_mbps": measurement.uplink_mbps,
                    "downlink_mbps": measurement.downlink_mbps,
                }
            ),
            explanation=explanation,
            metadata=_metadata(
                submission,
                expected_qos=expected_qos,
                outcome_bucket="scored_zero" if value == 0 else "scored",
                structural_valid=True,
                structural_validation_errors=[],
                kpi_fit=kpi_fit,
                **stability_metadata,
                latency_score=parameter_scores[BOUND_KEYS[0]],
                uplink_score=parameter_scores[BOUND_KEYS[1]],
                downlink_score=parameter_scores[BOUND_KEYS[2]],
                measured_jitter_ms=measurement.jitter_ms,
                measured_packet_loss_pct=measurement.packet_loss_pct,
                latency_pass_ratio=measurement.latency_pass_ratio,
                uplink_pass_ratio=measurement.uplink_pass_ratio,
                downlink_pass_ratio=measurement.downlink_pass_ratio,
                latency_cov=measurement.latency_cov,
                uplink_cov=measurement.uplink_cov,
                downlink_cov=measurement.downlink_cov,
            ),
        )

    return score
