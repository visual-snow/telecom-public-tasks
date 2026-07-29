"""The task registers and builds without touching docker."""

from pathlib import Path

import pytest
import yaml
from inspect_ai import Task

from ghost_change.agents import (
    DEEP_PLANNING,
    NOC_CRAFT,
    SCAFFOLDS,
    build,
)
from ghost_change.scorer import INJECTION_RECORD
from ghost_change.task import (
    COMPOSE_FILE,
    INSTRUCTIONS,
    WAR_ROOM,
    lean_noc_ghost_change,
)

from .conftest import ENV_DIR


def test_compose_file_points_at_the_environment():
    assert Path(COMPOSE_FILE) == ENV_DIR / "docker-compose.yml"


def test_task_builds():
    task = lean_noc_ghost_change()
    assert isinstance(task, Task)
    assert len(task.dataset) == 1
    assert task.scorer is not None


def test_workstation_is_default_sandbox():
    compose = yaml.safe_load(Path(COMPOSE_FILE).read_text())
    assert compose["services"]["workstation"].get("x-default") is True


def test_registered_for_inspect():
    import ghost_change

    assert "lean_noc_ghost_change" in ghost_change.__all__


def test_prompt_never_names_the_answer():
    # The agent must discover the fault; the prompts may name the topology but
    # never the injected device-parameter tuple or its cause. Scaffold prompts
    # are part of the agent-facing surface and are held to the same rule.
    surface = (INSTRUCTIONS + WAR_ROOM + DEEP_PLANNING + NOC_CRAFT).lower()
    # First word of cause_class only: "change" legitimately appears in the
    # prompts.
    record = INJECTION_RECORD
    for leak in (
        record["parameter"],
        record["interface"],
        record["change_ref"].lower(),
        record["cause_class"].split()[0],
    ):
        assert leak not in surface, leak


@pytest.mark.parametrize("scaffold", [pytest.param(s, id=s) for s in SCAFFOLDS])
def test_every_scaffold_builds_a_task(scaffold):
    task = lean_noc_ghost_change(agent=scaffold)
    assert isinstance(task, Task)


def test_unknown_scaffold_is_rejected():
    with pytest.raises(ValueError, match="unknown scaffold"):
        build("cowboy", INSTRUCTIONS)
