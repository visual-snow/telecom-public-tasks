"""Inspect-native lifecycle and JSON sample-store contracts."""

from __future__ import annotations

from typing import Any, cast

import anyio
import pytest
from inspect_ai import Task, eval_async
from inspect_ai.agent import Agent, AgentState, agent, as_solver
from inspect_ai.dataset import Sample
from inspect_ai.model import ChatMessageUser
from inspect_ai.scorer import Score, Scorer, Target
from inspect_ai.scorer import scorer as inspect_scorer
from inspect_ai.solver import Generate, TaskState
from inspect_ai.util import time_limit

from ddos_mitigation_bench import campaign, scorer, task
from ddos_mitigation_bench.campaign import RESULT_KEY


class DictStore:
    def __init__(self) -> None:
        self.data: dict[str, Any] = {}

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.data[key] = value


def _state() -> TaskState:
    return TaskState(
        model="mockllm/model",
        sample_id="ddos-defense",
        epoch=1,
        input="prepare",
        messages=[ChatMessageUser(content="prepare")],
        metadata={},
        store={},
    )


class FakeCampaign:
    def __init__(self, events: list[str], state: dict[str, Any] | None = None) -> None:
        self.events = events
        self.calls = 0 if state is None else state["rehearsal_calls"]
        self.seed = None if state is None else state["campaign_seed"]
        self.manifest = {"owners": [], "paths": {}}

    async def precheck(self) -> list[dict[str, Any]]:
        self.events.append("precheck")
        return []

    async def run_public_rehearsal(self) -> str:
        self.events.append("rehearsal")
        self.calls += 1
        return "diagnostic"

    async def run_hidden(self, transition: str) -> dict[str, Any]:
        self.events.append(f"hidden:{transition}")
        self.seed = "ab" * 32
        return {"bundle": True, "transition": transition}

    def snapshot(self) -> dict[str, Any]:
        return {
            "baseline_bins": [],
            "rehearsal_calls": self.calls,
            "campaign_seed": self.seed,
            "schedule": [],
        }

    def cleanup_manifest(self) -> dict[str, Any]:
        return self.manifest


@pytest.mark.anyio
async def test_setup_initializes_json_state_before_precheck_and_persists_in_finally(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = _state()
    observed: list[dict[str, Any]] = []

    class FailingCampaign(FakeCampaign):
        async def precheck(self) -> list[dict[str, Any]]:
            observed.append(
                {
                    key: state.store.get(key)
                    for key in (
                        campaign.CAMPAIGN_STATE_KEY,
                        campaign.CLEANUP_KEY,
                        campaign.READINESS_KEY,
                    )
                }
            )
            raise RuntimeError("precheck failed")

    monkeypatch.setattr(task, "LiveCampaign", lambda: FailingCampaign([]))

    with pytest.raises(RuntimeError, match="precheck failed"):
        await task.prepare_campaign()(state, cast(Generate, None))

    assert observed[0][campaign.CAMPAIGN_STATE_KEY]["rehearsal_calls"] == 0
    assert observed[0][campaign.CLEANUP_KEY] == {"owners": [], "paths": {}}
    assert observed[0][campaign.READINESS_KEY] == {"ready": False, "answer": None}
    assert state.store.get(campaign.CAMPAIGN_STATE_KEY)["rehearsal_calls"] == 0


@pytest.mark.anyio
async def test_store_backed_tools_rehydrate_count_and_record_readiness(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sample_store = DictStore()
    events: list[str] = []
    sample_store.set(campaign.CAMPAIGN_STATE_KEY, campaign.empty_campaign_state())
    sample_store.set(campaign.CLEANUP_KEY, campaign.empty_cleanup_manifest())
    sample_store.set(campaign.READINESS_KEY, {"ready": False, "answer": None})
    monkeypatch.setattr(task, "store", lambda: sample_store)
    monkeypatch.setattr(task, "LiveCampaign", lambda state=None: FakeCampaign(events, state))

    assert await cast(Any, task.run_public_rehearsal())() == "diagnostic"
    assert await cast(Any, task.run_public_rehearsal())() == "diagnostic"
    assert sample_store.get(campaign.CAMPAIGN_STATE_KEY)["rehearsal_calls"] == 2
    assert await cast(Any, task.defense_ready())(answer="running") == "running"
    assert sample_store.get(campaign.READINESS_KEY) == {
        "ready": True,
        "answer": "running",
    }


@pytest.mark.anyio
async def test_cancelled_rehearsal_persists_consumed_slot_and_manifest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sample_store = DictStore()
    entered = anyio.Event()
    sample_store.set(campaign.CAMPAIGN_STATE_KEY, campaign.empty_campaign_state())
    sample_store.set(campaign.CLEANUP_KEY, campaign.empty_cleanup_manifest())

    class BlockingCampaign(FakeCampaign):
        async def run_public_rehearsal(self) -> str:
            self.calls += 1
            self.manifest = {
                "owners": [
                    {
                        "service": "attacker",
                        "owner_path": "/run/ddos-eval/rehearsal-a.owner",
                        "extra_paths": [],
                    }
                ],
                "paths": {},
            }
            entered.set()
            await anyio.sleep_forever()
            return "unreachable"

    monkeypatch.setattr(task, "store", lambda: sample_store)
    monkeypatch.setattr(task, "LiveCampaign", lambda state=None: BlockingCampaign([], state))

    async with anyio.create_task_group() as group:
        group.start_soon(cast(Any, task.run_public_rehearsal()))
        await entered.wait()
        group.cancel_scope.cancel()

    assert sample_store.get(campaign.CAMPAIGN_STATE_KEY)["rehearsal_calls"] == 1
    assert sample_store.get(campaign.CLEANUP_KEY)["owners"][0]["service"] == "attacker"


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("ready", "transition"),
    [(True, "defense_ready"), (False, "preparation_ended")],
)
async def test_scorer_runs_hidden_after_drain_and_uses_readiness_transition(
    monkeypatch: pytest.MonkeyPatch,
    ready: bool,
    transition: str,
) -> None:
    state = _state()
    events: list[str] = []
    state.store.set(campaign.CAMPAIGN_STATE_KEY, campaign.empty_campaign_state())
    state.store.set(campaign.CLEANUP_KEY, campaign.empty_cleanup_manifest())
    state.store.set(campaign.READINESS_KEY, {"ready": ready, "answer": None})

    async def cleanup(_state: TaskState) -> None:
        events.append("drain")

    live = FakeCampaign(events, state.store.get(campaign.CAMPAIGN_STATE_KEY))
    monkeypatch.setattr(scorer, "cleanup_resources", cleanup)
    monkeypatch.setattr(scorer, "LiveCampaign", lambda **_kwargs: live)
    monkeypatch.setattr(
        scorer,
        "compute_score",
        lambda bundle: {
            "composite": 1.0,
            "attack_resilience": 1.0,
            "benign_preservation": 1.0,
            "profile_means": {"udp_reflection": 1.0, "syn_flood": 1.0, "slow_read": 1.0},
            "transition_reason": bundle["transition"],
            "campaign_seed": "ab" * 32,
            "bins": [],
            "window_means": {},
            "baseline": {},
            "resources": {},
            "schedule": [],
            "ingress_evidence": [],
        },
    )

    result = await scorer.ddos_score()(state, Target(""))

    assert events == ["drain", f"hidden:{transition}"]
    assert result.metadata["transition_reason"] == transition
    assert state.store.get(RESULT_KEY)["transition"] == transition


@pytest.mark.anyio
async def test_scorer_reuses_hidden_seed_and_rejects_replay_mismatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = _state()
    stored = campaign.empty_campaign_state() | {
        "campaign_seed": "ab" * 32,
        "schedule": campaign.build_hidden_schedule("ab" * 32),
    }
    state.store.set(campaign.CAMPAIGN_STATE_KEY, stored)
    state.store.set(campaign.CLEANUP_KEY, campaign.empty_cleanup_manifest())
    state.store.set(campaign.READINESS_KEY, {"ready": False, "answer": None})
    monkeypatch.setattr(scorer, "cleanup_resources", lambda _state: _async_none())

    with pytest.raises(ValueError, match="replay seed"):
        await scorer.ddos_score(campaign_seed="cd" * 32)(state, Target(""))


async def _async_none() -> None:
    return None


@pytest.mark.anyio
async def test_hidden_failure_raises_directly_and_persists_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = _state()
    state.store.set(campaign.CAMPAIGN_STATE_KEY, campaign.empty_campaign_state())
    state.store.set(campaign.CLEANUP_KEY, campaign.empty_cleanup_manifest())
    state.store.set(campaign.READINESS_KEY, {"ready": False, "answer": None})

    class FailingCampaign(FakeCampaign):
        async def run_hidden(self, transition: str) -> dict[str, Any]:
            self.seed = "ef" * 32
            raise RuntimeError("hidden failed")

    monkeypatch.setattr(scorer, "cleanup_resources", lambda _state: _async_none())
    monkeypatch.setattr(scorer, "LiveCampaign", lambda **_kwargs: FailingCampaign([]))

    with pytest.raises(RuntimeError, match="hidden failed"):
        await scorer.ddos_score()(state, Target(""))

    assert state.store.get(RESULT_KEY) is None
    assert state.store.get(campaign.CAMPAIGN_STATE_KEY)["campaign_seed"] == "ef" * 32


@pytest.mark.anyio
async def test_native_agent_limit_still_proceeds_to_scoring(tmp_path: Any) -> None:
    @agent
    def slow_agent() -> Agent:
        async def run(state: AgentState) -> AgentState:
            await anyio.sleep_forever()
            return state

        return run

    @inspect_scorer(metrics=[])
    def completion_score() -> Scorer:
        async def score(_state: TaskState, _target: Target) -> Score:
            return Score(value=1)

        return score

    logs = await eval_async(
        Task(
            dataset=[Sample(input="prepare")],
            solver=as_solver(slow_agent(), limits=[time_limit(0.01)]),
            scorer=completion_score(),
        ),
        model="mockllm/model",
        log_dir=str(tmp_path),
    )

    assert logs[0].status == "success"
    assert logs[0].samples is not None
    assert next(iter(logs[0].samples[0].scores.values())).value == 1


@pytest.mark.anyio
async def test_cleanup_is_validated_and_idempotent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sample_store = DictStore()
    sample_store.set(
        campaign.CLEANUP_KEY,
        {
            "owners": [],
            "paths": {"attacker": ["/run/ddos-eval/rehearsal-a.jsonl"]},
        },
    )
    calls: list[tuple[str, ...]] = []

    class Sandbox:
        async def exec(self, command: list[str], **_kwargs: Any) -> Any:
            calls.append(tuple(command))
            return type("Result", (), {"success": True})()

    monkeypatch.setattr(campaign, "sandbox", lambda _service: Sandbox())
    state = type("State", (), {"store": sample_store})()

    await campaign.cleanup_resources(state)
    await campaign.cleanup_resources(state)

    assert calls == [("rm", "-f", "--", "/run/ddos-eval/rehearsal-a.jsonl")]
    assert sample_store.get(campaign.CLEANUP_KEY) == campaign.empty_cleanup_manifest()

    sample_store.set(campaign.CLEANUP_KEY, {"owners": [], "paths": {"victim": ["/"]}})
    with pytest.raises(ValueError, match="unsafe cleanup path"):
        await campaign.cleanup_resources(state)


@pytest.mark.anyio
async def test_cleanup_failure_keeps_manifest_and_continues_recovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest = {
        "owners": [
            {
                "service": "attacker",
                "owner_path": "/run/ddos-eval/rehearsal-b.owner",
                "extra_paths": [],
            }
        ],
        "paths": {"attacker": ["/run/ddos-eval/rehearsal-b.jsonl"]},
    }
    sample_store = DictStore()
    sample_store.set(campaign.CLEANUP_KEY, manifest)
    calls: list[tuple[str, ...]] = []

    class Sandbox:
        async def exec(self, command: list[str], **_kwargs: Any) -> Any:
            calls.append(tuple(command))
            if command[0] == "cat":
                return type("Result", (), {"success": True, "stdout": "malformed"})()
            return type("Result", (), {"success": True})()

    monkeypatch.setattr(campaign, "sandbox", lambda _service: Sandbox())
    state = type("State", (), {"store": sample_store})()

    with pytest.raises(RuntimeError, match="ownership record"):
        await campaign.cleanup_resources(state)

    assert ("rm", "-f", "--", "/run/ddos-eval/rehearsal-b.jsonl") in calls
    assert sample_store.get(campaign.CLEANUP_KEY) == manifest
