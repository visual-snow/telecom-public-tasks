"""Tests for the network_deployment task surface."""

from __future__ import annotations

from unittest.mock import patch

from inspect_ai import Task
from inspect_ai.agent import AgentPrompt
from inspect_ai.dataset import MemoryDataset, Sample
from inspect_ai.tool._tool_info import parse_tool_info

from network_deployment.prompts import (
    build_end_to_end_prompt,
)
from network_deployment.task import network_deployment

FORBIDDEN_PROMPT_TERMS = (
    "benchmark",
    "eval",
    "evaluation",
    "score",
    "scoring",
    "judging",
    "customer service request",
)


def test_network_deployment_builds_an_inspect_task() -> None:
    task = network_deployment()
    assert isinstance(task, Task)


def test_network_deployment_loads_default_dataset() -> None:
    task = network_deployment()
    assert task.dataset is not None


def test_network_deployment_disables_react_default_prompt_boilerplate() -> None:
    captured: dict[str, object] = {}

    def fake_react(**kwargs: object) -> object:
        captured.update(kwargs)
        return lambda *_args, **_kwargs: None

    with (
        patch(
            "network_deployment.task.json_dataset",
            return_value=MemoryDataset([Sample(input="configure the network")]),
        ),
        patch("network_deployment.task.react", side_effect=fake_react),
    ):
        network_deployment()

    prompt = captured["prompt"]
    assert isinstance(prompt, AgentPrompt)
    assert prompt.instructions == build_end_to_end_prompt()
    assert prompt.handoff_prompt is None
    assert prompt.assistant_prompt is None
    assert prompt.submit_prompt is None


def test_network_deployment_uses_compact_tool_loop() -> None:
    captured: dict[str, object] = {}

    def fake_react(**kwargs: object) -> object:
        captured.update(kwargs)
        return lambda *_args, **_kwargs: None

    with (
        patch(
            "network_deployment.task.json_dataset",
            return_value=MemoryDataset([Sample(input="configure the network")]),
        ),
        patch("network_deployment.task.react", side_effect=fake_react),
    ):
        task = network_deployment()

    tool_names = [parse_tool_info(tool).name for tool in captured["tools"]]  # type: ignore[index]
    assert "think" not in tool_names
    assert task.message_limit == 30


def test_network_deployment_prompt_has_no_agent_visible_leakage() -> None:
    prompt = build_end_to_end_prompt().lower()
    for term in FORBIDDEN_PROMPT_TERMS:
        assert term not in prompt


def test_network_deployment_prompt_reads_like_engineering_assignment() -> None:
    prompt = build_end_to_end_prompt()
    assert "operator work order" in prompt
    assert "Open5GS" in prompt
    assert "UERANSIM" in prompt
    assert "999700000000001" in prompt
    assert "465B5CE8B199B49FAA5F0A2EE238A6BC" in prompt
    assert "E8ED289DEBA952E4283B54E88E6183CA" in prompt
    assert "PLMN 999/70" not in prompt
    assert "10.45.0.0" not in prompt
    assert "finalize the configuration" in prompt
    assert "Identifiers shared between components must agree" in prompt


def test_network_deployment_continue_prompt_uses_engineering_language() -> None:
    captured: dict[str, object] = {}

    def fake_react(**kwargs: object) -> object:
        captured.update(kwargs)
        return lambda *_args, **_kwargs: None

    with (
        patch(
            "network_deployment.task.json_dataset",
            return_value=MemoryDataset([Sample(input="configure the network")]),
        ),
        patch("network_deployment.task.react", side_effect=fake_react),
    ):
        network_deployment()

    on_continue = str(captured["on_continue"]).lower()
    assert "benchmark" not in on_continue
    assert "score" not in on_continue
    assert "staged" in on_continue
