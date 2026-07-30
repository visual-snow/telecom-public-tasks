"""EVi scorer for range-based parameter translation tasks.

Scores from ``state.output.completion`` only: the react/deepagent submit tool
places the submitted answer there, so no other surface needs parsing.
"""

from __future__ import annotations

import re

from inspect_ai.scorer import Score, Target, mean, scorer, stderr
from inspect_ai.solver import TaskState

_PARAMS = ("latency_ms", "uplink_mbps", "downlink_mbps")
_SHORT = ("Latency", "Uplink", "Downlink")
_TEXT_KEYS = ("latency", "uplink", "downlink")
_NUMBER_PATTERN = r"-?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"


def compute_parameter_score(x: float, a: float, b: float) -> float:
    """EVi scoring: 1.0 inside [a,b], decays outside."""
    if x < 0:
        return 0.0
    if a <= x <= b:
        return 1.0
    if x > b:
        return b / x
    denominator = -(10 / a) * x + 11
    if denominator <= 0:
        return 0.0
    return 1.0 / denominator

_NO_SUBMISSION = Score(
    value={"ev_score": 0.0},
    answer="[No submission]",
)

Ranges = dict[str, list[float]]


def _parse_submission(text: str) -> Ranges | None:
    """Parse 'latency: [5, 20], uplink: [10, 50], downlink: [10, 100]' from anywhere in text."""
    ranges: Ranges = {}
    for key, param in zip(_TEXT_KEYS, _PARAMS):
        pattern = re.compile(
            rf"{key}(?:_m(?:s|bps))?\s*:\s*\[\s*({_NUMBER_PATTERN})\s*,\s*({_NUMBER_PATTERN})\s*]",
            re.IGNORECASE,
        )
        m = pattern.search(text)
        if not m:
            return None
        ranges[param] = [float(m.group(1)), float(m.group(2))]
    return ranges


def _score_range(
    submitted: list[float], gt_min: float, gt_max: float,
) -> tuple[float, float]:
    """Score a submitted [min, max] range against ground truth endpoints."""
    min_score = compute_parameter_score(submitted[0], gt_min, gt_min)
    max_score = compute_parameter_score(submitted[1], gt_max, gt_max)
    return min_score, max_score


def _format_explanation(
    submission: Ranges, bounds: Ranges, scores: dict[str, tuple[float, float]]
) -> str:
    """Format submitted vs ground truth ranges with per-endpoint scores."""
    parts = []
    for param, short in zip(_PARAMS, _SHORT):
        submitted = submission[param]
        gt = bounds[param]
        min_s, max_s = scores[param]
        parts.append(
            f"{short}: [{submitted[0]}, {submitted[1]}] "
            f"(expected [{gt['min']}, {gt['max']}]) "
            f"min={min_s:.3f} max={max_s:.3f} avg={((min_s + max_s) / 2):.3f}"
        )
    return "; ".join(parts)


@scorer(metrics={"ev_score": [mean(), stderr()]})
def ev_scorer():
    """Score telco parameter range submissions via endpoint EVi scoring."""

    async def score(state: TaskState, target: Target) -> Score:
        submission = _parse_submission(state.output.completion)
        if not submission:
            return _NO_SUBMISSION

        bounds = state.metadata["bounds"]
        scores = {
            param: _score_range(submission[param], bounds[param]["min"], bounds[param]["max"])
            for param in _PARAMS
        }
        param_scores = [(min_s + max_s) / 2 for min_s, max_s in scores.values()]

        return Score(
            value={"ev_score": sum(param_scores) / len(param_scores)},
            answer=str(submission),
            explanation=_format_explanation(submission, bounds, scores),
        )

    return score
