"""EVi scorer for range-based parameter translation tasks.

Solver-agnostic: scores from state.output.completion text only.
Works identically for react agent and human_cli solvers.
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


def _submission_from_store(state: TaskState) -> Ranges | None:
    """Read the tool submission first; text parsing is only a human-cli fallback."""
    from optimal_sla.task import Submission

    store = state.store_as(Submission)
    if getattr(store, "submitted", False) is not True:
        return None
    ranges = {
        "latency_ms": store.latency_ms,
        "uplink_mbps": store.uplink_mbps,
        "downlink_mbps": store.downlink_mbps,
    }
    if any(values is None for values in ranges.values()):
        return None
    return ranges  # type: ignore[return-value]


def _candidate_texts(state: TaskState) -> list[str]:
    """Return text surfaces that may contain a fallback range answer."""
    texts = [state.output.completion]
    for message in getattr(state, "messages", []) or []:
        texts.append(str(getattr(message, "text", getattr(message, "content", ""))))
        for tool_call in getattr(message, "tool_calls", []) or []:
            view = getattr(tool_call, "view", None)
            texts.append(str(getattr(view, "content", "")))
            arguments = getattr(tool_call, "arguments", {})
            if isinstance(arguments, dict):
                texts.extend(str(value) for value in arguments.values())
    return [text for text in texts if text]


def _submission_from_text(state: TaskState) -> Ranges | None:
    for text in _candidate_texts(state):
        submission = _parse_submission(text)
        if submission is not None:
            return submission
    return None


def _score_range(
    submitted: list[float], gt_min: float, gt_max: float,
) -> tuple[float, float]:
    """Score a submitted [min, max] range against ground truth endpoints."""
    min_score = compute_parameter_score(submitted[0], gt_min, gt_min)
    max_score = compute_parameter_score(submitted[1], gt_max, gt_max)
    return min_score, max_score


def _format_explanation(submission: Ranges, bounds: Ranges) -> str:
    """Format submitted vs ground truth ranges with per-endpoint scores."""
    parts = []
    for param, short in zip(_PARAMS, _SHORT):
        submitted = submission[param]
        gt = bounds[param]
        min_s, max_s = _score_range(submitted, gt["min"], gt["max"])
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
        submission = _submission_from_store(state) or _submission_from_text(state)
        if not submission:
            return _NO_SUBMISSION

        bounds = state.metadata["bounds"]
        param_scores = []

        for param in _PARAMS:
            min_s, max_s = _score_range(submission[param], bounds[param]["min"], bounds[param]["max"])
            param_scores.append((min_s + max_s) / 2)

        return Score(
            value={"ev_score": sum(param_scores) / len(param_scores)},
            answer=str(submission),
            explanation=_format_explanation(submission, bounds),
        )

    return score
