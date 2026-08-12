"""Public assembly contracts for the Inspect-native task and agent."""

from __future__ import annotations

import inspect
from pathlib import Path
from typing import Any

import pytest
from inspect_ai.tool import ToolDef

from ddos_mitigation_bench import task
from ddos_mitigation_bench.environment import PROGRAMMABLE_COMPOSE_FILE


@pytest.mark.parametrize(
    ("agent_name", "prompt_key"),
    [("react", "prompt"), ("deepagent", "instructions")],
)
def test_task_uses_native_inspect_agents_with_the_same_defense_tools(
    monkeypatch: pytest.MonkeyPatch,
    agent_name: str,
    prompt_key: str,
) -> None:
    captured: dict[str, Any] = {}
    sentinels = {
        "agent": object(),
        "solver": task.prepare_campaign(),
        "bash": object(),
        "text_editor": object(),
        "rehearsal": object(),
        "ready": object(),
    }

    monkeypatch.setattr(task, "bash", lambda **kwargs: (sentinels["bash"], kwargs))
    monkeypatch.setattr(
        task, "text_editor", lambda **kwargs: (sentinels["text_editor"], kwargs)
    )
    monkeypatch.setattr(task, "run_public_rehearsal", lambda: sentinels["rehearsal"])
    monkeypatch.setattr(task, "defense_ready", lambda: sentinels["ready"])
    monkeypatch.setattr(
        task,
        agent_name,
        lambda **kwargs: captured.update(kwargs) or sentinels["agent"],
    )
    monkeypatch.setattr(
        task,
        "as_solver",
        lambda selected, limits: captured.update(selected=selected, limits=limits)
        or sentinels["solver"],
    )

    task.ddos_defense(agent=agent_name, tool_timeout=17)

    assert captured["selected"] is sentinels["agent"]
    assert captured[prompt_key] == task.PROMPT
    assert captured["tools"] == [
        (sentinels["bash"], {"timeout": 17, "sandbox": "default"}),
        (sentinels["text_editor"], {"timeout": 17}),
        sentinels["rehearsal"],
    ]
    assert captured["submit"].tool is sentinels["ready"]
    assert not hasattr(task, "ddos_agent")


def test_rehearsal_tool_uses_native_serial_execution() -> None:
    definition = ToolDef(task.run_public_rehearsal())

    assert definition.name == "run_public_rehearsal"
    assert definition.parallel is False
    assert definition.parameters.properties == {}


def test_oracle_script_reaps_only_its_owned_prior_state_and_reports_startup_log() -> None:
    script = task.DDOS_DEFENSE_ORACLE_SCRIPT

    assert "/run/solution/haproxy.pid" in script
    assert "/proc/$pid/cmdline" in script
    assert "kill -TERM -- -$pid" in script
    assert "nft delete table inet e2e_behavior" in script
    assert "nft delete table ip e2e_behavior_nat" in script
    assert "cat /run/solution/haproxy.log >&2" in script


def test_task_is_native_and_keeps_setup_and_scoring_outside_agent_limits() -> None:
    signature = inspect.signature(task.ddos_defense)
    assert list(signature.parameters) == [
        "turn_limit",
        "preparation_time_limit",
        "epochs",
        "campaign_seed",
        "tool_timeout",
        "agent",
    ]
    assert [parameter.default for parameter in signature.parameters.values()] == [
        250,
        2700,
        2,
        None,
        300,
        "deepagent",
    ]

    built = task.ddos_defense(epochs=3)

    assert built.version == "0.0.0"
    assert built.setup is not None
    assert built.solver is not None
    assert built.scorer is not None
    assert built.cleanup is task.cleanup_resources
    assert built.turn_limit is None
    assert built.time_limit is None
    assert built.sandbox.type == "docker"
    assert Path(built.sandbox.config) == PROGRAMMABLE_COMPOSE_FILE.resolve()
    assert built.epochs == 3


@pytest.mark.parametrize(
    "factory,kwargs",
    [
        (task.ddos_defense, {"turn_limit": 0}),
        (task.ddos_defense, {"preparation_time_limit": 0}),
        (task.ddos_defense, {"epochs": 0}),
        (task.ddos_defense, {"tool_timeout": 0}),
        (task.ddos_defense, {"campaign_seed": "not-a-seed"}),
        (task.ddos_defense, {"agent": "ddos_agent"}),
    ],
)
def test_public_factories_reject_invalid_parameters(factory: Any, kwargs: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        factory(**kwargs)
