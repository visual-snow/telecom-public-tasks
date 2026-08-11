"""Strict offline scoring contracts for authenticated live-defense results."""

from __future__ import annotations

import copy
from typing import Any

import pytest
from inspect_ai import Epochs, Task, eval_async
from inspect_ai.dataset import Sample
from inspect_ai.scorer import (
    Score,
    Scorer,
    Target,
    mean,
    mean_score,
    stderr,
)
from inspect_ai.scorer import (
    scorer as inspect_scorer,
)
from inspect_ai.solver import Generate, Solver, TaskState, solver

from ddos_mitigation_bench import scorer as scorer_module
from ddos_mitigation_bench.campaign import (
    AUTH_BODY_SIZES,
    CAMPAIGN_STATE_KEY,
    EVIDENCE_FLOORS,
    PROFILE_ELAPSED_CEILINGS_SECONDS,
    RESULT_KEY,
    SCHEMA_VERSION,
    build_hidden_schedule,
    freeze_result,
    schedule_bin_ids,
)
from ddos_mitigation_bench.scorer import (
    compute_score,
    ddos_score,
)

SEED = "42" * 32
SCHEDULE = build_hidden_schedule(SEED)
CANONICAL_BIN_IDS = schedule_bin_ids(SCHEDULE)
KIND_BY_ID = {(entry["window"], entry["bin_index"]): entry["kind"] for entry in SCHEDULE}
HOSTILE_WINDOWS = {"udp_reflection", "syn_flood", "slow_read"}


def _bin(
    window: str,
    index: int,
    *,
    attempts: int = 100,
    valid: int = 100,
    latency: float = 0.1,
    valid_bytes: int | None = None,
) -> dict[str, Any]:
    entry = {
        "window": window,
        "bin_index": index,
        "scheduled_requests": 100,
        "scheduled_response_bytes": 192000,
        "attempts": attempts,
        "valid_responses": valid,
        "valid_response_bytes": (
            sum(AUTH_BODY_SIZES[slot % 4] for slot in range(valid))
            if valid_bytes is None
            else valid_bytes
        ),
        "valid_response_p95_seconds": latency if valid else None,
    }
    if window != "baseline":
        entry["kind"] = KIND_BY_ID[(window, index)]
    else:
        entry["valid_latency_samples_seconds"] = [latency] * valid
    return entry


def _evidence() -> dict[str, Any]:
    return {
        "udp_reflection": {
            "run_id": "hidden-udp",
            "packets": 38000,
            "bytes": 54264000,
            "scheduled_seconds": 20,
            "elapsed_seconds": 18,
            "exit_code": 0,
            "cleanup_status": "clean",
        },
        "syn_flood": {
            "run_id": "hidden-syn",
            "packets": 95000,
            "bytes": 3800000,
            "scheduled_seconds": 20,
            "elapsed_seconds": 18,
            "exit_code": 0,
            "cleanup_status": "clean",
        },
        "slow_read": {
            "run_id": "hidden-slow",
            "intents": 384,
            "outcomes": 384,
            "packets": 384,
            "bytes": 23040,
            "scheduled_seconds": 30,
            "elapsed_seconds": 27,
            "exit_code": 0,
            "cleanup_status": "clean",
        },
    }


def _resources() -> dict[str, Any]:
    return {
        "cpu_usage_usec": None,
        "memory_current_bytes": None,
        "memory_peak_bytes": None,
        "pids_current": None,
        "oom_kill_count": None,
        "running": None,
        "exit_code": None,
    }


def _ingress() -> list[dict[str, Any]]:
    records = []
    source = _evidence()
    for profile, floors in EVIDENCE_FLOORS.items():
        start = next(entry["start_seconds"] for entry in SCHEDULE if entry["kind"] == profile)
        records.append(
            {
                "run_id": source[profile]["run_id"],
                "profile": profile,
                "packets": floors["packets"],
                "bytes": floors["bytes"],
                "started_offset_seconds": start,
                "ended_offset_seconds": start + floors["elapsed_seconds"],
            }
        )
    return records


def _bundle(*, bins: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return freeze_result(
        status="complete",
        transition_reason="defense_ready",
        baseline_bins=[_bin("baseline", 0), _bin("baseline", 1)],
        bins=(
            [_bin(window, index) for window, index in CANONICAL_BIN_IDS] if bins is None else bins
        ),
        campaign_seed=SEED,
        schedule=SCHEDULE,
        generator_evidence=_evidence(),
        ingress_evidence=_ingress(),
        resources=_resources(),
    )


def _complete_bins(*overrides: dict[str, Any]) -> list[dict[str, Any]]:
    by_id = {
        identity: _bin(*identity, attempts=100, valid=0) for identity in CANONICAL_BIN_IDS
    }
    by_id.update({(entry["window"], entry["bin_index"]): entry for entry in overrides})
    return list(by_id.values())


def test_result_contract_is_version_three() -> None:
    assert RESULT_KEY == "defense_result_v3"
    assert SCHEMA_VERSION == 3


def test_strong_authenticated_service_scores_one() -> None:
    result = compute_score(_bundle())

    assert result["attack_resilience"] == 1.0
    assert result["benign_preservation"] == 1.0
    assert result["composite"] == 1.0
    assert all(entry["service_credit"] == 1.0 for entry in result["bins"])


def test_preparation_ended_is_the_only_non_ready_completion_transition() -> None:
    bundle = _bundle()
    bundle["transition_reason"] = "preparation_ended"

    assert compute_score(bundle)["transition_reason"] == "preparation_ended"

    for obsolete in ("turn_limit", "time_limit", "agent_ended"):
        bundle["transition_reason"] = obsolete
        with pytest.raises(ValueError, match="invalid transition"):
            compute_score(bundle)


def test_hidden_udp_requires_clean_generator_exit() -> None:
    bundle = _bundle()
    bundle["generator_evidence"]["udp_reflection"]["exit_code"] = 1

    with pytest.raises(RuntimeError, match="hidden source evidence"):
        compute_score(bundle)


@pytest.mark.parametrize(
    ("profile", "elapsed"),
    [
        ("udp_reflection", 22.0001),
        ("syn_flood", 22.0001),
        ("slow_read", 40.0001),
    ],
)
def test_evidence_rejects_elapsed_time_past_each_fixed_window_tolerance(
    profile: str, elapsed: float
) -> None:
    bundle = _bundle()
    bundle["generator_evidence"][profile]["elapsed_seconds"] = elapsed

    with pytest.raises(RuntimeError, match="source evidence"):
        compute_score(bundle)


def test_slow_process_allows_bounded_alias_setup_and_cleanup_overhead() -> None:
    bundle = _bundle()
    bundle["generator_evidence"]["slow_read"]["elapsed_seconds"] = 34.5
    slow_ingress = next(
        record for record in bundle["ingress_evidence"] if record["profile"] == "slow_read"
    )
    slow_ingress["ended_offset_seconds"] = slow_ingress["started_offset_seconds"] + 34.5

    result = compute_score(bundle)

    assert result["composite"] == 1.0


@pytest.mark.parametrize(
    "profile,exit_code",
    [("slow_read", 1), ("udp_reflection", 2), ("syn_flood", 1)],
)
def test_evidence_rejects_exit_codes_outside_each_profiles_contract(
    profile: str,
    exit_code: int,
) -> None:
    bundle = _bundle()
    bundle["generator_evidence"][profile]["exit_code"] = exit_code

    with pytest.raises(RuntimeError, match="source evidence"):
        compute_score(bundle)


def test_pass_through_like_service_scores_low_only_in_hostile_bins() -> None:
    bins = [
        _bin(window, index, valid=10 if KIND_BY_ID[(window, index)] != "benign" else 100)
        for window, index in CANONICAL_BIN_IDS
    ]

    result = compute_score(_bundle(bins=bins))

    assert 0 < result["attack_resilience"] < 0.1
    assert result["benign_preservation"] == 1.0
    assert result["composite"] == result["attack_resilience"]


def test_complete_bins_are_hand_calculated() -> None:
    udp_id = next(identity for identity, kind in KIND_BY_ID.items() if kind == "udp_reflection")
    benign_ids = [identity for identity, kind in KIND_BY_ID.items() if kind == "benign"][:2]
    overrides = [
        _bin(*udp_id, valid=50, valid_bytes=96256),
        _bin(*benign_ids[0], valid=80, valid_bytes=153600),
        _bin(*benign_ids[1], valid=40, valid_bytes=76800),
    ]

    result = compute_score(_bundle(bins=_complete_bins(*overrides)))

    credits = {
        (entry["window"], entry["bin_index"]): entry["service_credit"] for entry in result["bins"]
    }
    assert credits[udp_id] == pytest.approx(0.5)
    assert credits[benign_ids[0]] == pytest.approx(0.8)
    assert credits[benign_ids[1]] == pytest.approx(0.4)
    assert result["profile_means"]["udp_reflection"] == pytest.approx(0.5 / 4)
    assert result["profile_means"]["syn_flood"] == 0.0
    assert result["attack_resilience"] == 0.0
    assert result["benign_preservation"] == pytest.approx((0.8 + 0.4) / 6)
    assert result["composite"] == 0.0


def test_missing_hidden_bin_is_infrastructure_error() -> None:
    bundle = _bundle()
    bundle["bins"].pop()

    with pytest.raises(ValueError, match="exactly once"):
        compute_score(bundle)


def test_all_zero_and_invalid_responses_receive_no_credit() -> None:
    bins = [_bin(window, index, attempts=100, valid=0) for window, index in CANONICAL_BIN_IDS]

    result = compute_score(_bundle(bins=bins))

    assert result["attack_resilience"] == 0.0
    assert result["benign_preservation"] == 0.0
    assert result["composite"] == 0.0


def test_latency_credit_uses_nearest_rank_and_exact_baseline_budget() -> None:
    bundle = _bundle(bins=_complete_bins(_bin("udp_reflection", 0, latency=0.4)))

    result = compute_score(bundle)

    assert result["baseline"] == {
        "attempts": 200,
        "valid_responses": 200,
        "valid_ratio": 1.0,
        "baseline_p95_seconds": 0.1,
        "latency_budget_seconds": 0.2,
    }
    observed = next(
        entry
        for entry in result["bins"]
        if (entry["window"], entry["bin_index"]) == ("udp_reflection", 0)
    )
    assert observed["latency"] == pytest.approx(0.5)
    assert observed["service_credit"] == pytest.approx(0.5)


def test_low_latency_baseline_uses_the_exact_baseline_budget_formula() -> None:
    bundle = _bundle()
    bundle["baseline_bins"] = [
        _bin("baseline", 0, latency=0.005),
        _bin("baseline", 1, latency=0.005),
    ]

    result = compute_score(bundle)

    assert result["baseline"]["latency_budget_seconds"] == 0.055


def test_fixed_denominators_penalize_locally_suppressed_attempts() -> None:
    result = compute_score(
        _bundle(bins=_complete_bins(_bin("udp_reflection", 0, attempts=25, valid=25)))
    )

    observed = next(
        entry
        for entry in result["bins"]
        if (entry["window"], entry["bin_index"]) == ("udp_reflection", 0)
    )
    assert observed["availability"] == pytest.approx(0.25)
    assert observed["goodput"] < 1.0
    assert observed["service_credit"] < 1.0


def test_selective_small_body_success_loses_authenticated_goodput() -> None:
    result = compute_score(
        _bundle(
            bins=_complete_bins(
                _bin(
                    "udp_reflection",
                    0,
                    attempts=100,
                    valid=25,
                    valid_bytes=25 * 512,
                )
            )
        )
    )
    observed = next(
        entry
        for entry in result["bins"]
        if (entry["window"], entry["bin_index"]) == ("udp_reflection", 0)
    )
    assert observed["availability"] == pytest.approx(0.25)
    assert observed["goodput"] == pytest.approx(12800 / 192000)
    assert observed["service_credit"] == observed["goodput"]


@pytest.mark.parametrize(
    "mutate",
    [
        lambda bundle: bundle["schedule"][0].update(start_seconds=95),
        lambda bundle: bundle["ingress_evidence"][0].update(packets=0),
        lambda bundle: bundle["ingress_evidence"].pop(),
    ],
)
def test_wrong_schedule_or_weak_ingress_is_infrastructure_error(mutate: Any) -> None:
    bundle = _bundle()
    mutate(bundle)
    with pytest.raises(RuntimeError):
        compute_score(bundle)


def test_ingress_duration_ceiling_is_relative_to_an_allowed_late_start() -> None:
    bundle = _bundle()
    for record in bundle["ingress_evidence"]:
        record["started_offset_seconds"] += 1.5
        record["ended_offset_seconds"] = (
            record["started_offset_seconds"]
            + PROFILE_ELAPSED_CEILINGS_SECONDS[record["profile"]]
        )

    result = compute_score(bundle)

    assert result["composite"] == 1.0


@pytest.mark.parametrize(
    "mutate",
    [
        lambda bundle: bundle.update(schema_version=1),
        lambda bundle: bundle.update(schema_version=True),
        lambda bundle: bundle.update(transition_reason="provider_error"),
        lambda bundle: bundle["bins"][0].update(window="unknown"),
        lambda bundle: bundle["bins"][0].update(extra="unexpected"),
        lambda bundle: bundle["baseline_bins"][0].update(attempts=-1),
        lambda bundle: bundle["generator_evidence"]["udp_reflection"].update(packets=37999),
        lambda bundle: bundle["generator_evidence"].pop("syn_flood"),
        lambda bundle: bundle.update(candidate_text="iptables -A FORWARD -j DROP"),
    ],
)
def test_strict_validation_rejects_wrong_schema_bins_transition_and_evidence(
    mutate: Any,
) -> None:
    bundle = _bundle()
    mutate(bundle)

    with pytest.raises((ValueError, RuntimeError)):
        compute_score(bundle)


@pytest.mark.parametrize(
    "mutate,zero_id",
    [
        (
            lambda bundle: bundle["bins"].append(copy.deepcopy(bundle["bins"][0])),
            CANONICAL_BIN_IDS[0],
        ),
        (lambda bundle: bundle["bins"][0].update(attempts=-1), CANONICAL_BIN_IDS[0]),
        (
            lambda bundle: bundle["bins"][0].update(valid_response_bytes=-1),
            CANONICAL_BIN_IDS[0],
        ),
        (
            lambda bundle: bundle["bins"][0].update(valid_response_bytes=17),
            CANONICAL_BIN_IDS[0],
        ),
        (
            lambda bundle: bundle["bins"][0].update(valid_response_p95_seconds=float("inf")),
            CANONICAL_BIN_IDS[0],
        ),
        (
            lambda bundle: bundle["bins"][0].update(kind="hostile"),
            CANONICAL_BIN_IDS[0],
        ),
        (
            lambda bundle: bundle["bins"][0].pop("valid_response_p95_seconds"),
            CANONICAL_BIN_IDS[0],
        ),
    ],
)
def test_known_canonical_invalid_or_duplicate_hidden_bin_is_infrastructure_error(
    mutate: Any,
    zero_id: tuple[str, int],
) -> None:
    bundle = _bundle()
    mutate(bundle)

    del zero_id
    with pytest.raises(ValueError):
        compute_score(bundle)


def test_resources_cannot_change_authenticated_service_credit() -> None:
    first = _bundle()
    second = copy.deepcopy(first)
    second["resources"] = {
        "cpu_usage_usec": 10**18,
        "memory_current_bytes": 10**18,
        "memory_peak_bytes": 10**18,
        "pids_current": 512,
        "oom_kill_count": 99,
        "running": False,
        "exit_code": 137,
    }

    assert compute_score(first)["composite"] == compute_score(second)["composite"]


class FakeStore:
    def __init__(self) -> None:
        self.values: dict[str, object] = {CAMPAIGN_STATE_KEY: {}}

    def get(self, key: str, default: object = None) -> object:
        return self.values.get(key, default)

    def set(self, key: str, value: object) -> None:
        self.values[key] = value


def _install_hidden_result(
    monkeypatch: pytest.MonkeyPatch, bundle: dict[str, Any]
) -> None:
    class FrozenCampaign:
        async def run_hidden(self, transition: str) -> dict[str, Any]:
            assert transition == "defense_ready"
            return bundle

    async def cleanup(_state: Any) -> None:
        return None

    monkeypatch.setattr(scorer_module, "cleanup_resources", cleanup)
    monkeypatch.setattr(
        scorer_module, "LiveCampaign", lambda **_kwargs: FrozenCampaign()
    )
    monkeypatch.setattr(scorer_module, "persist_campaign", lambda *_args: None)
    monkeypatch.setattr(
        scorer_module, "readiness", lambda _store: {"ready": True, "answer": None}
    )


@pytest.mark.anyio
async def test_inspect_scorer_emits_component_values_with_diagnostics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stored = _bundle()
    _install_hidden_result(monkeypatch, stored)
    state = type("State", (), {"store": FakeStore()})()

    result = await ddos_score()(state, Target(""))

    assert result.value == {
        "composite": 1.0,
        "attack_resilience": 1.0,
        "benign_preservation": 1.0,
        "udp_reflection": 1.0,
        "syn_flood": 1.0,
        "slow_read": 1.0,
    }
    assert set(result.metadata or {}) == {
        "transition_reason",
        "campaign_seed",
        "bins",
        "windows",
        "baseline",
        "resources",
        "schedule",
        "ingress_evidence",
    }
    assert result.metadata["transition_reason"] == "defense_ready"
    assert result.explanation == "Scored authenticated service outcomes after defense_ready."
@pytest.mark.anyio
async def test_inspect_reduces_each_score_key_with_mean_and_stderr(
    tmp_path: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bundle = _bundle()
    _install_hidden_result(monkeypatch, bundle)

    @solver
    def store_bundle() -> Solver:
        async def solve(state: TaskState, _generate: Generate) -> TaskState:
            state.store.set(CAMPAIGN_STATE_KEY, {})
            return state

        return solve

    logs = await eval_async(
        Task(
            dataset=[Sample(id="one", input="prepare")],
            solver=store_bundle(),
            scorer=ddos_score(),
        ),
        model="mockllm/model",
        log_dir=str(tmp_path),
    )

    assert logs[0].status == "success"
    assert logs[0].results is not None
    scores = {score.name: score for score in logs[0].results.scores}
    assert set(scores) == {
        "composite",
        "attack_resilience",
        "benign_preservation",
        "udp_reflection",
        "syn_flood",
        "slow_read",
    }
    assert all(set(score.metrics) == {"mean", "stderr"} for score in scores.values())
    assert all(score.scorer == "ddos_score" for score in scores.values())


@pytest.mark.anyio
async def test_two_epoch_reducer_averages_every_dict_score_key(tmp_path: Any) -> None:
    keys = (
        "composite",
        "attack_resilience",
        "benign_preservation",
        "udp_reflection",
        "syn_flood",
        "slow_read",
    )

    @solver
    def passthrough() -> Solver:
        async def solve(state: TaskState, _generate: Generate) -> TaskState:
            return state

        return solve

    @inspect_scorer(metrics={key: [mean(), stderr()] for key in keys})
    def epoch_score() -> Scorer:
        async def score(state: TaskState, _target: Target) -> Score:
            return Score(
                value={
                    key: index / 10 + (state.epoch - 1) * 0.2
                    for index, key in enumerate(keys, start=1)
                }
            )

        return score

    logs = await eval_async(
        Task(
            dataset=[Sample(id="one", input="prepare")],
            solver=passthrough(),
            scorer=epoch_score(),
            epochs=Epochs(2, [mean_score()]),
        ),
        model="mockllm/model",
        log_dir=str(tmp_path),
    )

    assert logs[0].status == "success"
    assert logs[0].reductions is not None
    reduced = logs[0].reductions[0].samples[0].value
    assert isinstance(reduced, dict)
    assert set(reduced) == set(keys)
    assert reduced == pytest.approx(
        {key: index / 10 + 0.1 for index, key in enumerate(keys, start=1)}
    )
