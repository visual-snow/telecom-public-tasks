"""Tests for the NaN-aware aggregation metrics."""

from __future__ import annotations

import math

import pytest
from inspect_ai.scorer import SampleScore, Score

from network_deployment.metrics import nanmean, nanstderr


def _sample(value: float, sample_id: int = 0) -> SampleScore:
    return SampleScore(score=Score(value=value), sample_id=sample_id)


class TestNanMean:
    def test_returns_mean_of_finite_values(self) -> None:
        scores = [_sample(0.5, 1), _sample(0.7, 2), _sample(0.9, 3)]
        assert nanmean()(scores) == pytest.approx(0.7)

    def test_ignores_nan_samples(self) -> None:
        scores = [_sample(0.5, 1), _sample(float("nan"), 2), _sample(0.9, 3)]
        assert nanmean()(scores) == pytest.approx(0.7)

    def test_returns_nan_when_all_samples_are_nan(self) -> None:
        scores = [_sample(float("nan"), 1), _sample(float("nan"), 2)]
        assert math.isnan(nanmean()(scores))

    def test_returns_nan_for_empty_input(self) -> None:
        assert math.isnan(nanmean()([]))


class TestNanStderr:
    def test_returns_zero_for_single_finite_sample(self) -> None:
        assert nanstderr()([_sample(0.5, 1)]) == 0.0

    def test_returns_zero_when_all_samples_are_nan(self) -> None:
        scores = [_sample(float("nan"), 1), _sample(float("nan"), 2)]
        assert nanstderr()(scores) == 0.0

    def test_returns_zero_for_empty_input(self) -> None:
        assert nanstderr()([]) == 0.0

    def test_drops_nan_before_computing_stderr(self) -> None:
        # 0.0 and 1.0 have sample-std=sqrt(0.5), n=2 → sd / sqrt(n) = 0.5
        scores = [
            _sample(0.0, 1),
            _sample(1.0, 2),
            _sample(float("nan"), 3),
        ]
        assert nanstderr()(scores) == pytest.approx(0.5)
