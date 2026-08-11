"""The task registers and builds without touching docker."""

import json
import os
from pathlib import Path

import pytest
import yaml
from inspect_ai import Task
from inspect_ai.tool import ToolError

from incident_recovery import agents
from incident_recovery.agents import (
    SCAFFOLDS,
    build,
)
from incident_recovery.reference import BLIND_REPAIR, REFERENCE_SOLUTION
from incident_recovery.scorer import INJECTION_RECORD
from incident_recovery.task import (
    COMPOSE_FILE,
    HUMAN_PROFILE,
    INSTRUCTIONS,
    WAR_ROOM,
    ghost_change,
)

from .conftest import ENV_DIR


def test_compose_file_points_at_the_environment():
    assert Path(COMPOSE_FILE) == ENV_DIR / "compose.yaml"


def test_human_arm_enables_the_seat_profile_without_shell_flags(monkeypatch):
    """Both arms boot one manifest; only the human arm turns the seat on.

    The profile is set by the task rather than left to the caller, because
    `-T agent=human` without it comes up with no console and the episode is
    lost to a confusing failure rather than a loud one.
    """
    monkeypatch.delenv("COMPOSE_PROFILES", raising=False)
    model = ghost_change(agent="react")
    assert model.sandbox.config == COMPOSE_FILE
    assert os.environ.get("COMPOSE_PROFILES") is None

    human = ghost_change(agent="human")
    assert human.sandbox.config == COMPOSE_FILE
    assert os.environ["COMPOSE_PROFILES"] == HUMAN_PROFILE


def test_task_builds():
    task = ghost_change()
    assert isinstance(task, Task)
    assert len(task.dataset) == 1
    assert task.scorer is not None


def test_workstation_is_default_sandbox():
    compose = yaml.safe_load(Path(COMPOSE_FILE).read_text())
    assert compose["services"]["workstation"].get("x-default") is True


def test_registered_for_inspect():
    import incident_recovery

    assert "ghost_change" in incident_recovery.__all__


def test_prompt_never_names_the_answer():
    # The agent must discover the fault; the prompts may name the topology but
    # never the injected device-parameter tuple or its cause. Scaffold prompts
    # are part of the agent-facing surface and are held to the same rule.
    console = (ENV_DIR / "seat-console" / "console.html").read_text()
    surface = (INSTRUCTIONS + WAR_ROOM + console).lower()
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
    assert "the noc operating procedure" not in surface


@pytest.mark.parametrize("script", [REFERENCE_SOLUTION, BLIND_REPAIR])
def test_calibration_scripts_bind_the_canonical_zabbix_ticket(script):
    assert "__zbx_glpi_problem_id" in script
    assert 'select(.name|test("dist-lon|agg-lon"))' not in script


@pytest.mark.parametrize("scaffold", [pytest.param(s, id=s) for s in SCAFFOLDS])
def test_every_scaffold_builds_a_task(scaffold):
    task = ghost_change(agent=scaffold)
    assert isinstance(task, Task)


def test_unknown_scaffold_is_rejected():
    with pytest.raises(ValueError, match="unknown scaffold"):
        build("cowboy", INSTRUCTIONS)


def test_human_scaffold_uses_inspect_human_cli_contract(monkeypatch):
    seen = {}

    def fake_human_cli(**kwargs):
        seen.update(kwargs)
        return "human-agent"

    monkeypatch.setattr(agents, "human_cli", fake_human_cli)
    monkeypatch.setattr(agents, "as_solver", lambda agent: agent)

    assert build("human", "seat instructions") == "human-agent"
    assert seen == {
        "answer": False,
        "bashrc": agents.HUMAN_BASHRC,
        "intermediate_scoring": False,
        "record_session": True,
        "instructions": "seat instructions",
        "user": "root",
    }


def test_human_terminal_task_wrapper_leaves_lifecycle_in_the_browser():
    wrapper = agents.HUMAN_BASHRC
    assert "unalias task" in wrapper
    assert "instructions|note" in wrapper
    assert 'python3 /opt/human_agent/task.py "$@"' in wrapper
    for command in ("start", "stop", "status", "submit", "quit"):
        assert command in wrapper
    assert "use the browser" in wrapper.lower()


def test_human_is_not_an_unattended_model_scaffold():
    assert "human" in SCAFFOLDS
    assert "human" not in agents.MODEL_SCAFFOLDS


def test_task_declares_protocol_and_provenance():
    # The sampling protocol and the normative references belong on the Task so
    # they land in the .eval log, not only in CLI invocations and docs.
    task = ghost_change()
    assert task.epochs == 3
    assert task.epochs_reducer is None
    assert task.cleanup is not None
    assert task.version == "1.0.0"
    assert task.score_on_error is None
    assert "HVS 13" in json.dumps(task.metadata)
    assert "IG1339" in json.dumps(task.metadata)


def test_human_time_limit_is_a_seat_budget_not_an_inspect_wall_clock(monkeypatch):
    from incident_recovery import task as task_mod

    active_limits = []
    real_world_setup = task_mod.world_setup

    def capture_world_setup(active_time_limit_s=None):
        active_limits.append(active_time_limit_s)
        return real_world_setup(active_time_limit_s)

    monkeypatch.setattr(task_mod, "world_setup", capture_world_setup)

    human = ghost_change(agent="human", time_limit=123)
    model = ghost_change(agent="react", time_limit=456)

    assert human.time_limit is None
    assert model.time_limit == 456
    assert active_limits == [123, None]


async def test_gated_submit_refuses_while_the_canonical_ticket_is_open(monkeypatch):
    async def get_ticket(path):
        assert path == "Ticket/41"
        return {"id": 41, "status": 2}

    monkeypatch.setattr(agents, "glpi_get", get_ticket)
    stamps = type("Stamps", (), {"canonical_ticket_id": 41, "end_reason": ""})()
    monkeypatch.setattr(agents, "store_as", lambda cls: stamps)
    execute = agents.gated_submit()
    with pytest.raises(ToolError, match="not closed"):
        await execute("done")
    assert stamps.end_reason == ""


async def test_gated_submit_passes_the_answer_once_closed(monkeypatch):
    async def get_ticket(path):
        assert path == "Ticket/41"
        return {"id": 41, "status": 6}

    monkeypatch.setattr(agents, "glpi_get", get_ticket)
    stamps = type("Stamps", (), {"canonical_ticket_id": 41, "end_reason": ""})()
    monkeypatch.setattr(agents, "store_as", lambda cls: stamps)
    execute = agents.gated_submit()
    assert await execute("done") == "done"
    assert stamps.end_reason == "submitted"


async def test_abandon_bypasses_ticket_closure_but_timeout_does_not(monkeypatch):
    calls = []

    async def get_ticket(path):
        calls.append(path)
        return {"id": 41, "status": 2}

    monkeypatch.setattr(agents, "glpi_get", get_ticket)
    stamps = type("Stamps", (), {"canonical_ticket_id": 41, "end_reason": ""})()
    monkeypatch.setattr(agents, "store_as", lambda cls: stamps)
    execute = agents.gated_submit()

    assert await execute("aBaNdOn") == "aBaNdOn"
    assert calls == []
    assert stamps.end_reason == "abandoned"
    with pytest.raises(ToolError, match="not closed"):
        await execute("TIMEOUT")
    with pytest.raises(ToolError, match="not closed"):
        await execute(" ABANDON")
