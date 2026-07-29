"""NaN-aware aggregation metrics for the end-to-end deployment scorer.

Inspect's stock `mean()` / `stderr()` use `np.mean` / `np.std` and are not
NaN-aware: a single `float("nan")` poisons the whole run's mean. The
deployment scorer emits NaN for samples flagged `environment_invalid`
(a sandbox-side capacity shortfall, not a model failure). These metrics
let those samples drop out of the aggregate while preserving the NaN
signal in `Score.value`.
"""

from __future__ import annotations

from typing import cast

import numpy as np
from inspect_ai.scorer import Metric, SampleScore, metric


@metric
def nanmean() -> Metric:
    """Mean over scores, ignoring NaN samples. Returns NaN if every sample is NaN."""

    def metric(scores: list[SampleScore]) -> float:
        values = np.array([score.score.as_float() for score in scores], dtype=float)
        if values.size == 0 or np.all(np.isnan(values)):
            return float("nan")
        return cast(float, np.nanmean(values).item())

    return metric


# ddof=1 unbiased sample-std divides by n-1, undefined for n<2.
_MIN_STDERR_SAMPLES = 2


@metric
def nanstderr() -> Metric:
    """Standard error of the mean over non-NaN scores using Central Limit Theorem.

    Returns 0 when fewer than 2 non-NaN samples are available, matching
    Inspect's stock `stderr()` semantics for under-sized populations.
    """

    def metric(scores: list[SampleScore]) -> float:
        values = np.array([score.score.as_float() for score in scores], dtype=float)
        finite = values[~np.isnan(values)]
        n = finite.size
        if n < _MIN_STDERR_SAMPLES:
            return 0.0
        sample_std = np.std(finite, ddof=1)
        return cast(float, (sample_std / np.sqrt(n)).item())

    return metric
