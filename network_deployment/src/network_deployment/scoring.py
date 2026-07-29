"""EVi scoring primitives for network deployment."""

from __future__ import annotations

from network_deployment.config import (
    BOUND_KEYS,
    LATENCY_KEY,
    PARAM_SHORT_NAMES,
)


def compute_parameter_score(x: float, a: float, b: float) -> float:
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


def compute_service_band_score(param: str, value: float, a: float, b: float) -> float:
    """Score a measured KPI against the requested service band."""
    if value < 0:
        return 0.0
    if param == LATENCY_KEY and value < a:
        return 1.0
    return compute_parameter_score(value, a, b)


def combine_parameter_scores(param_scores: dict[str, float]) -> float:
    """Combine KPI dimensions with worst-dimension dominance."""
    if not param_scores:
        return 0.0
    scores = list(param_scores.values())
    return 0.75 * min(scores) + 0.25 * (sum(scores) / len(scores))


def compute_kpi_fit(
    values: tuple[float, float, float],
    bounds: dict[str, dict[str, float]],
) -> tuple[float, dict[str, float]]:
    """Compute service-band KPI fit and per-parameter scores."""
    param_scores: dict[str, float] = {}
    for key, value in zip(BOUND_KEYS, values):
        bound = bounds[key]
        param_scores[key] = compute_service_band_score(
            key,
            value,
            bound["min"],
            bound["max"],
        )
    return combine_parameter_scores(param_scores), param_scores


def format_ev_explanation(
    values: tuple[float, float, float],
    bounds: dict[str, dict[str, float]],
    param_scores: dict[str, float],
    *,
    value_format: str = "",
) -> str:
    parts = []
    for short_name, key, value in zip(PARAM_SHORT_NAMES, BOUND_KEYS, values):
        bound = bounds.get(key, {})
        formatted = f"{value:{value_format}}" if value_format else str(value)
        parts.append(
            f"{short_name}: {formatted} "
            f"(range [{bound.get('min')}-{bound.get('max')}]) = "
            f"{param_scores[key]:.3f}"
        )
    return "; ".join(parts)
