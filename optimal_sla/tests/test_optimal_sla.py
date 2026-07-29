"""Unit tests for the optimal_sla sub-eval (3-KPI range translation)."""

import json
from asyncio import run
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from inspect_ai import Task
from inspect_ai.scorer import Target
from inspect_ai.solver import TaskState

from optimal_sla.scorer import (
    _parse_submission,
    _score_range,
    compute_parameter_score,
    ev_scorer,
)
from optimal_sla.task import (
    DATASET_PATH,
    MESSAGE_LIMIT,
    SYSTEM_PROMPT,
    Submission,
    _normalize_sample,
    optimal_sla,
)

EXPECTED_FULL_SAMPLES = 24
EXPECTED_SUBSET_SAMPLES = 7
PERFECT_SCORE = 1.0
EVAL_SUBSET_PATH = (
    Path(__file__).resolve().parents[1] / "src" / "optimal_sla" / "datasets" / "eval_subset.json"
)


@pytest.mark.parametrize(
    ("x", "a", "b", "expected"),
    [
        (5.0, 5.0, 20.0, 1.0),
        (12.5, 5.0, 20.0, 1.0),
        (20.0, 5.0, 20.0, 1.0),
        (40.0, 5.0, 20.0, 0.5),
        (200.0, 5.0, 20.0, 0.1),
        (-1.0, 5.0, 20.0, 0.0),
        (0.0, 5.0, 20.0, 1.0 / 11.0),
    ],
)
def test_compute_parameter_score_known_values(
    x: float, a: float, b: float, expected: float
) -> None:
    assert compute_parameter_score(x, a, b) == pytest.approx(expected)


def test_compute_parameter_score_decays_monotonically_above_max() -> None:
    a, b = 5.0, 20.0
    higher = compute_parameter_score(50.0, a, b)
    even_higher = compute_parameter_score(100.0, a, b)
    assert higher > even_higher > 0.0


def test_compute_parameter_score_decays_monotonically_below_min() -> None:
    a, b = 5.0, 20.0
    closer = compute_parameter_score(4.0, a, b)
    further = compute_parameter_score(1.0, a, b)
    assert closer > further > 0.0


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "latency: [5, 20], uplink: [10, 50], downlink: [10, 100]",
            {
                "latency_ms": [5.0, 20.0],
                "uplink_mbps": [10.0, 50.0],
                "downlink_mbps": [10.0, 100.0],
            },
        ),
        (
            "Final answer -- LATENCY: [0.5, 1.5], UPLINK: [200, 2000], DOWNLINK: [2, 20]!",
            {
                "latency_ms": [0.5, 1.5],
                "uplink_mbps": [200.0, 2000.0],
                "downlink_mbps": [2.0, 20.0],
            },
        ),
        (
            "latency_ms: [5e0, 2e1], uplink_mbps: [1.0e1, 50], downlink_mbps: [10, 100]",
            {
                "latency_ms": [5.0, 20.0],
                "uplink_mbps": [10.0, 50.0],
                "downlink_mbps": [10.0, 100.0],
            },
        ),
    ],
)
def test_parse_submission_extracts_three_ranges(
    text: str, expected: dict[str, list[float]]
) -> None:
    assert _parse_submission(text) == expected


def test_parse_submission_returns_none_when_a_param_is_missing() -> None:
    text = "latency: [5, 20], uplink: [10, 50]"
    assert _parse_submission(text) is None


def test_score_range_perfect_at_endpoints() -> None:
    min_s, max_s = _score_range([5.0, 20.0], 5.0, 20.0)
    assert min_s == pytest.approx(PERFECT_SCORE)
    assert max_s == pytest.approx(PERFECT_SCORE)


def test_optimal_sla_task_loads_default_dataset() -> None:
    benchmark = optimal_sla()

    assert isinstance(benchmark, Task)
    assert benchmark.message_limit == MESSAGE_LIMIT
    assert benchmark.sandbox is None
    samples = list(benchmark.dataset)
    assert len(samples) == EXPECTED_FULL_SAMPLES


def test_optimal_sla_default_path_resolves_inside_package() -> None:
    assert DATASET_PATH.exists()
    assert DATASET_PATH.name == "dataset_full.json"


def test_optimal_sla_samples_carry_bounds_with_short_keys() -> None:
    benchmark = optimal_sla()

    for sample in benchmark.dataset:
        bounds = sample.metadata["bounds"]
        assert set(bounds) == {"latency_ms", "uplink_mbps", "downlink_mbps"}
        for endpoints in bounds.values():
            assert set(endpoints) == {"min", "max"}
            assert endpoints["min"] <= endpoints["max"]


def test_eval_subset_collapses_verbose_bound_keys_to_short() -> None:
    benchmark = optimal_sla(dataset_path=str(EVAL_SUBSET_PATH))
    samples = list(benchmark.dataset)

    assert len(samples) == EXPECTED_SUBSET_SAMPLES
    raw = json.loads(EVAL_SUBSET_PATH.read_text())
    assert all(
        set(record["metadata"]["bounds"])
        == {
            "Estimated Network Max Latency (unit: ms)",
            "Uplink bit rate (traffic from one device towards the network) (mbit/s)",
            "Downlink bit rate (traffic from the network towards one device) (mbit/s)",
        }
        for record in raw
    )
    for sample in samples:
        assert set(sample.metadata["bounds"]) == {
            "latency_ms",
            "uplink_mbps",
            "downlink_mbps",
        }


def test_normalize_sample_uses_no_rag_prompt_by_default() -> None:
    record = {
        "id": "x",
        "input": "hello",
        "metadata": {
            "bounds": {
                "latency_ms": {"min": 1.0, "max": 2.0},
                "uplink_mbps": {"min": 1.0, "max": 2.0},
                "downlink_mbps": {"min": 1.0, "max": 2.0},
            }
        },
    }
    sample = _normalize_sample(record)
    system_msg = sample.input[0]
    assert "search tool" not in system_msg.text
    assert "submit_params" in system_msg.text
    assert SYSTEM_PROMPT.split("{country}")[0] in system_msg.text


def test_optimal_sla_rag_mode_attaches_retrieval_and_a_sandbox() -> None:
    task = optimal_sla(use_rag=True)
    assert task.sandbox is not None
    assert task.metadata["retrieval"] is True


def test_optimal_sla_default_mode_has_no_sandbox() -> None:
    task = optimal_sla()
    assert task.sandbox is None
    assert task.metadata["retrieval"] is False


def test_rag_mode_raises_the_message_limit() -> None:
    # An episode that runs out of turns mid-lookup is not a measurement of the
    # answer, so retrieval gets more room than the closed-book variant.
    assert optimal_sla(use_rag=True).message_limit > optimal_sla().message_limit


def _state_with_completion(
    completion: str, bounds: dict[str, dict[str, float]]
) -> TaskState:
    state = MagicMock(spec=TaskState)
    state.output = MagicMock()
    state.output.completion = completion
    state.metadata = {"bounds": bounds}
    return state


def _state_with_store(
    submission: Submission, bounds: dict[str, dict[str, float]]
) -> TaskState:
    state = _state_with_completion("unparseable fallback text", bounds)
    state.store_as.return_value = submission
    return state


_BOUNDS = {
    "latency_ms": {"min": 5.0, "max": 20.0},
    "uplink_mbps": {"min": 10.0, "max": 50.0},
    "downlink_mbps": {"min": 10.0, "max": 100.0},
}


def test_ev_scorer_perfect_score_for_exact_endpoint_submission() -> None:
    completion = "latency: [5, 20], uplink: [10, 50], downlink: [10, 100]"
    score = run(ev_scorer()(_state_with_completion(completion, _BOUNDS), Target("")))
    assert score.value == {"ev_score": pytest.approx(PERFECT_SCORE)}


def test_ev_scorer_prefers_tool_store_over_completion_text() -> None:
    submission = Submission(
        latency_ms=[5.0, 20.0],
        uplink_mbps=[10.0, 50.0],
        downlink_mbps=[10.0, 100.0],
        submitted=True,
    )
    score = run(ev_scorer()(_state_with_store(submission, _BOUNDS), Target("")))
    assert score.value == {"ev_score": pytest.approx(PERFECT_SCORE)}


def test_ev_scorer_falls_back_to_message_tool_call_view_text() -> None:
    state = _state_with_completion("", _BOUNDS)
    tool_call = MagicMock()
    tool_call.view.content = (
        '<invoke name="submit_params"><parameter name="answer">'
        "latency: [5, 20], uplink: [10, 50], downlink: [10, 100]"
    )
    message = MagicMock()
    message.text = ""
    message.tool_calls = [tool_call]
    state.messages = [message]

    score = run(ev_scorer()(state, Target("")))

    assert score.value == {"ev_score": pytest.approx(PERFECT_SCORE)}


def test_ev_scorer_zero_when_no_submission_parsed() -> None:
    score = run(ev_scorer()(_state_with_completion("just thinking out loud", _BOUNDS), Target("")))
    assert score.value == {"ev_score": 0.0}
    assert score.answer == "[No submission]"


def test_ev_scorer_partial_credit_for_off_range_submission() -> None:
    completion = "latency: [40, 80], uplink: [10, 50], downlink: [10, 100]"
    score = run(ev_scorer()(_state_with_completion(completion, _BOUNDS), Target("")))
    ev = score.value["ev_score"]
    assert 0.0 < ev < PERFECT_SCORE


def test_optimal_sla_resolves_through_package_export() -> None:
    from optimal_sla import optimal_sla as package_export

    assert callable(package_export)
