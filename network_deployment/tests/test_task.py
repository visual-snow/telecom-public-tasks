"""The task gives agents a filesystem, not a bespoke harness."""

from __future__ import annotations

import inspect
from unittest.mock import patch

from inspect_ai.agent import AgentPrompt
from inspect_ai.dataset import MemoryDataset, Sample
from inspect_ai.tool._tool_info import parse_tool_info

from network_deployment.task import build_prompt, network_deployment


def _react_arguments() -> dict[str, object]:
    captured: dict[str, object] = {}

    def fake_react(**kwargs: object) -> object:
        captured.update(kwargs)
        return lambda *_args, **_kwargs: None

    with (
        patch(
            "network_deployment.task.load_dataset",
            return_value=MemoryDataset([Sample(input="configure the network")]),
        ),
        patch("network_deployment.task.react", side_effect=fake_react),
    ):
        network_deployment()
    return captured


def test_agent_gets_only_standard_bash_and_python() -> None:
    tools = [
        parse_tool_info(tool).description
        for tool in _react_arguments()["tools"]  # type: ignore[index]
    ]

    assert tools == [
        "Use this function to execute bash commands.",
        (
            "Use the python function to execute Python code.\n\n"
            "The Python tool executes single-run Python scripts. Important notes:\n"
            "1. Each execution is independent - no state is preserved between runs\n"
            "2. You must explicitly use print() statements to see any output\n"
            "3. Simply writing expressions (like in notebooks) will not display results\n"
            "4. The script cannot accept interactive input during execution\n"
            "5. Return statements alone won't produce visible output\n"
            "6. All variables and imports are cleared between executions\n"
            "7. Standard output (via print()) is the only way to see results"
        ),
    ]
    assert _react_arguments()["submit"] is True


def test_task_has_no_agent_harness_selector() -> None:
    assert tuple(inspect.signature(network_deployment).parameters) == (
        "operator_dir",
        "compose_path",
    )


def test_prompt_defines_the_file_contract() -> None:
    prompt = build_prompt()

    for name in (
        "nrf.yaml",
        "amf.yaml",
        "smf.yaml",
        "upf.yaml",
        "gnb.yaml",
        "ue.yaml",
        "subscriber.js",
        "upf-network.sh",
    ):
        assert name in prompt
    assert "/templates" in prompt
    assert "/config/READY" in prompt


def test_react_uses_only_the_assignment_prompt() -> None:
    prompt = _react_arguments()["prompt"]

    assert isinstance(prompt, AgentPrompt)
    assert prompt.instructions == build_prompt()
    assert prompt.handoff_prompt is None
    assert prompt.assistant_prompt is None
    assert prompt.submit_prompt is None


def test_task_uses_inspect_docker_lifecycle() -> None:
    task = network_deployment()

    assert task.sandbox is not None
    assert task.sandbox.type == "docker"
    assert task.message_limit == 50
