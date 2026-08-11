"""_wait polling and _exec_checked contracts: the pure half of world_setup (no docker)."""

import json
from types import SimpleNamespace
from uuid import UUID

import pytest

from incident_recovery import solver
from incident_recovery.solver import _exec_checked, _wait


async def test_wait_returns_when_predicate_true():
    async def ready() -> bool:
        return True

    await _wait(ready, timeout_s=5, message="unused")


async def test_wait_raises_with_message_on_timeout():
    async def never() -> bool:
        return False

    with pytest.raises(RuntimeError, match="OSPF never converged"):
        await _wait(never, timeout_s=0, message="OSPF never converged")


async def test_wait_repolls_until_true(monkeypatch):
    monkeypatch.setattr(solver, "_POLL_S", 0)
    calls = 0

    async def eventually() -> bool:
        nonlocal calls
        calls += 1
        return calls >= 3

    await _wait(eventually, timeout_s=5, message="unused")
    assert calls == 3


def _fake_sandbox(success: bool):
    async def exec(cmd):
        return SimpleNamespace(success=success, stderr="vtysh: boom")

    return lambda name: SimpleNamespace(exec=exec)


async def test_exec_checked_raises_with_stderr_on_failure(monkeypatch):
    monkeypatch.setattr(solver, "sandbox", _fake_sandbox(success=False))
    with pytest.raises(RuntimeError, match=r"dist-lon: vtysh -c fail failed\nvtysh: boom"):
        await _exec_checked("dist-lon", ["vtysh", "-c", "fail"])


async def test_exec_checked_passes_on_success(monkeypatch):
    monkeypatch.setattr(solver, "sandbox", _fake_sandbox(success=True))
    await _exec_checked("dist-lon", ["vtysh", "-c", "ok"])


async def test_cleanup_resets_hidden_and_isolated_persona_state(monkeypatch):
    calls = []

    async def exec(cmd):
        calls.append(cmd)
        return SimpleNamespace(success=True)

    monkeypatch.setattr(solver, "sandbox", lambda name: SimpleNamespace(exec=exec))
    await solver.clear_world(SimpleNamespace())

    assert calls == [
        [
            "rm",
            "-f",
            "/world/state.json",
            "/world/approvals.json",
            "/persona-state/dispatch.json",
        ]
    ]


async def test_human_run_config_is_atomic_and_contains_only_sanitized_binding(
    monkeypatch,
):
    calls = []

    async def exec(cmd, input=None):
        calls.append((cmd, input))
        return SimpleNamespace(success=True, stderr="")

    monkeypatch.setattr(solver, "sandbox", lambda name: SimpleNamespace(exec=exec))
    run_id = await solver._write_human_run_config(41, 123)

    cmd, raw = calls[0]
    payload = json.loads(raw)
    assert set(payload) == {"run_id", "canonical_ticket_id", "active_limit_s"}
    UUID(payload["run_id"])
    assert run_id == payload["run_id"]
    assert payload["canonical_ticket_id"] == 41
    assert payload["active_limit_s"] == 123
    assert cmd[:2] == ["sh", "-c"]
    assert "mv" in cmd[2]
    assert "/human-control/run.json" in cmd[2]


async def test_incident_ids_are_bound_by_exact_name_time_and_zabbix_link(monkeypatch):
    problems = [
        {
            "eventid": "old",
            "name": "OSPF neighbor state change on dist-lon",
            "clock": "1786093199",
            "tags": [{"tag": "__zbx_glpi_problem_id", "value": "7"}],
        },
        {
            "eventid": "canonical",
            "name": "OSPF neighbor state change on dist-lon",
            "clock": "1786093201",
            "tags": [{"tag": "__zbx_glpi_problem_id", "value": "41"}],
        },
        {
            "eventid": "sibling",
            "name": "OSPF neighbor state change on agg-lon",
            "clock": "1786093202",
            "tags": [],
        },
        {
            "eventid": "dist-syslog",
            "name": "OSPF interval mismatch on dist-lon (syslog)",
            "clock": "1786093202",
            "tags": [],
        },
        {
            "eventid": "agg-syslog",
            "name": "OSPF interval mismatch on agg-lon (syslog)",
            "clock": "1786093202",
            "tags": [],
        },
        {
            "eventid": "unrelated",
            "name": "Link down on dist-lon",
            "clock": "1786093203",
            "tags": [{"tag": "__zbx_glpi_problem_id", "value": "99"}],
        },
    ]

    async def zbx(method, params):
        assert method == "problem.get"
        assert params["selectTags"] == "extend"
        return problems

    async def glpi(path):
        assert path == "Ticket/41"
        return {"id": 41, "status": 2}

    monkeypatch.setattr(solver, "_zbx", zbx)
    monkeypatch.setattr(solver, "glpi_get", glpi)

    identity = await solver._resolve_incident_ids("2026-08-07T09:00:00+00:00")

    assert identity == (
        "canonical",
        ["agg-syslog", "canonical", "dist-syslog", "sibling"],
        41,
    )


async def test_incident_binding_waits_for_every_exact_incident_event(monkeypatch):
    async def zbx(method, params):
        return [
            {
                "eventid": "canonical",
                "name": "OSPF neighbor state change on dist-lon",
                "clock": "1786093201",
                "tags": [{"tag": "__zbx_glpi_problem_id", "value": "41"}],
            }
        ]

    monkeypatch.setattr(solver, "_zbx", zbx)
    assert await solver._resolve_incident_ids("2026-08-07T09:00:00+00:00") is None


async def test_ambiguous_canonical_incident_fails_setup_loudly(monkeypatch):
    async def zbx(method, params):
        return [
            {
                "eventid": eventid,
                "name": "OSPF neighbor state change on dist-lon",
                "clock": "1786093201",
                "tags": [{"tag": "__zbx_glpi_problem_id", "value": "41"}],
            }
            for eventid in ("one", "two")
        ]

    monkeypatch.setattr(solver, "_zbx", zbx)
    with pytest.raises(RuntimeError, match="exactly one canonical"):
        await solver._resolve_incident_ids("2026-08-07T09:00:00+00:00")


async def test_duplicate_noncanonical_incident_event_fails_setup_loudly(monkeypatch):
    problems = [
        {
            "eventid": str(index),
            "name": name,
            "clock": "1786093201",
            "tags": (
                [{"tag": "__zbx_glpi_problem_id", "value": "41"}]
                if name == solver.CANONICAL_EVENT_NAME
                else []
            ),
        }
        for index, name in enumerate(sorted(solver.INCIDENT_EVENT_NAMES))
    ]
    problems.append(
        {
            "eventid": "duplicate",
            "name": "OSPF neighbor state change on agg-lon",
            "clock": "1786093202",
            "tags": [],
        }
    )

    async def zbx(method, params):
        return problems

    monkeypatch.setattr(solver, "_zbx", zbx)
    with pytest.raises(RuntimeError, match="exactly one current post-injection"):
        await solver._resolve_incident_ids("2026-08-07T09:00:00+00:00")


async def test_duplicate_is_loud_even_while_other_incident_events_are_pending(
    monkeypatch,
):
    async def zbx(method, params):
        return [
            {
                "eventid": eventid,
                "name": "OSPF neighbor state change on agg-lon",
                "clock": "1786093201",
                "tags": [],
            }
            for eventid in ("one", "two")
        ]

    monkeypatch.setattr(solver, "_zbx", zbx)
    with pytest.raises(RuntimeError, match="exactly one current post-injection"):
        await solver._resolve_incident_ids("2026-08-07T09:00:00+00:00")
