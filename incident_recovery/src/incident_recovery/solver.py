"""World preparation: converge, enable change-audit, inject the fault, gate.

Injection runs after boot-health so the agent never sees a pre-broken boot log. All
of this happens on harness surfaces (routers and world-controller), never on the
agent's seat, so the episode start is invisible to the agent.
"""

import asyncio
import json
from collections.abc import Awaitable, Callable
from datetime import datetime
from uuid import uuid4

from inspect_ai.solver import Generate, Solver, TaskState, solver
from inspect_ai.util import sandbox, span, store_as

from incident_recovery.scorer import (
    EXPECTED_FULL,
    ROUTERS,
    WorldStamps,
    _full_neighbors,
    _zbx,
    glpi_get,
)

CONVERGE_TIMEOUT_S = 120
MANIFEST_TIMEOUT_S = 60
APPROVER_TIMEOUT_S = 30
INCIDENT_BIND_TIMEOUT_S = 180
_POLL_S = 3

CANONICAL_EVENT_NAME = "OSPF neighbor state change on dist-lon"
INCIDENT_EVENT_NAMES = {
    CANONICAL_EVENT_NAME,
    "OSPF neighbor state change on agg-lon",
    "OSPF interval mismatch on dist-lon (syslog)",
    "OSPF interval mismatch on agg-lon (syslog)",
}
_GLPI_PROBLEM_ID_TAG = "__zbx_glpi_problem_id"

# Same freshness read as the compose healthcheck: the approver touches its
# heartbeat each cycle. A dead approver never lands an approval, so it must
# fail setup here instead of grading every episode 0.0.
_APPROVER_FRESH_CMD = [
    "sh",
    "-c",
    "test $(( $(date +%s) - $(stat -c %Y /tmp/approver.heartbeat 2>/dev/null || echo 0) )) -lt 30",
]


async def _exec_checked(service: str, cmd: list[str]) -> None:
    """Run a side-effecting harness command; fail fast on any error."""
    result = await sandbox(service).exec(cmd)
    if not result.success:
        raise RuntimeError(f"{service}: {' '.join(cmd)} failed\n{result.stderr}")


async def _write_human_run_config(canonical_ticket_id: int, active_limit_s: int) -> str:
    """Atomically publish only the binding the browser seat is allowed to know."""
    run_id = str(uuid4())
    payload = json.dumps(
        {
            "run_id": run_id,
            "canonical_ticket_id": canonical_ticket_id,
            "active_limit_s": active_limit_s,
        }
    )
    temporary = f"/human-control/.run.json.{run_id}.tmp"
    result = await sandbox("world-controller").exec(
        [
            "sh",
            "-c",
            f'umask 077; cat > "{temporary}" && mv "{temporary}" /human-control/run.json',
        ],
        input=payload,
    )
    if not result.success:
        raise RuntimeError(f"human run config write failed\n{result.stderr}")
    return run_id


async def _wait(predicate: Callable[[], Awaitable[bool]], timeout_s: int, message: str) -> None:
    deadline = asyncio.get_running_loop().time() + timeout_s
    while asyncio.get_running_loop().time() < deadline:
        if await predicate():
            return
        await asyncio.sleep(_POLL_S)
    raise RuntimeError(message)


async def _resolve_incident_ids(
    injected_at_iso: str,
) -> tuple[str, list[str], int] | None:
    """Resolve the injected incident from current, exact-name Zabbix problems."""
    problems = await _zbx(
        "problem.get",
        {
            "output": ["eventid", "name", "clock"],
            "selectTags": "extend",
            "source": 0,
            "object": 0,
        },
    )
    injected_at = int(datetime.fromisoformat(injected_at_iso).timestamp())
    incident = [
        problem
        for problem in problems
        if problem.get("name") in INCIDENT_EVENT_NAMES
        and int(problem.get("clock", 0)) >= injected_at
    ]
    canonical = [problem for problem in incident if problem.get("name") == CANONICAL_EVENT_NAME]
    if len(canonical) > 1:
        raise RuntimeError("expected exactly one canonical current Zabbix event")
    counts = {
        name: sum(problem.get("name") == name for problem in incident)
        for name in INCIDENT_EVENT_NAMES
    }
    if any(count > 1 for count in counts.values()):
        raise RuntimeError("expected exactly one current post-injection problem per incident event")
    if any(count == 0 for count in counts.values()):
        return None

    links = [
        tag["value"]
        for tag in canonical[0].get("tags", [])
        if tag.get("tag") == _GLPI_PROBLEM_ID_TAG and tag.get("value")
    ]
    if not links:
        return None
    if len(set(links)) != 1:
        raise RuntimeError("canonical Zabbix event has ambiguous GLPI problem IDs")
    try:
        ticket_id = int(links[0])
    except ValueError as exc:
        raise RuntimeError("canonical Zabbix event has an invalid GLPI problem ID") from exc
    ticket = await glpi_get(f"Ticket/{ticket_id}")
    if not isinstance(ticket, dict) or int(ticket.get("id", 0)) != ticket_id:
        raise RuntimeError("canonical Zabbix event links to a missing GLPI ticket")
    return (
        str(canonical[0]["eventid"]),
        sorted(str(problem["eventid"]) for problem in incident),
        ticket_id,
    )


@solver
def world_setup(active_time_limit_s: int | None = None) -> Solver:
    """Inject and bind the incident; retain any human active-seat budget."""

    async def solve(state: TaskState, generate: Generate) -> TaskState:
        async def converged() -> bool:
            # List comprehension on purpose: a genexp with await is
            # an async generator and sync all() raises TypeError on it.
            return all([await _full_neighbors(r) == n for r, n in EXPECTED_FULL.items()])

        async with span("converge"):
            await _wait(converged, CONVERGE_TIMEOUT_S, "OSPF never converged before injection")

        # Enable command accounting at runtime, before the fault, so every
        # config write the agent could make is captured. The injection's own
        # vtysh write IS logged; the scorer excludes it by timestamp (writes at
        # or before the injected_at stamp are ignored, and cli.py stamps
        # injected_at after the write). Not written to memory: golden config is
        # untouched.
        async with span("arm-audit"):
            for router in ROUTERS:
                await _exec_checked(
                    router, ["vtysh", "-c", "configure terminal", "-c", "log commands"]
                )

        async with span("inject"):
            await _exec_checked("world-controller", ["lean-world", "inject", "ghost-change"])
            # Carry the stamp in the Store so the scorer and the log read what
            # setup saw, not a score-time sandbox re-read.
            raw = await sandbox("world-controller").exec(["cat", "/world/state.json"])
            if not raw.success:
                raise RuntimeError(f"state.json read failed\n{raw.stderr}")
            stamps = store_as(WorldStamps)
            stamps.injected_at = json.loads(raw.stdout)["faults"]["ghost-change"]["injected_at"]
            stamps.human_time_limit_s = active_time_limit_s

            async def adjacency_dropped() -> bool:
                return await _full_neighbors("agg-lon") < EXPECTED_FULL["agg-lon"]

            await _wait(
                adjacency_dropped,
                MANIFEST_TIMEOUT_S,
                "ghost-change never manifested: agg-dist adjacency still Full",
            )

            identity: tuple[str, list[str], int] | None = None

            async def incident_bound() -> bool:
                nonlocal identity
                identity = await _resolve_incident_ids(stamps.injected_at)
                return identity is not None

            await _wait(
                incident_bound,
                INCIDENT_BIND_TIMEOUT_S,
                "canonical Zabbix event or linked GLPI ticket never appeared",
            )
            if identity is None:  # _wait guarantees this; keep type and failure explicit.
                raise RuntimeError("canonical incident identity was not resolved")
            (
                stamps.canonical_event_id,
                stamps.incident_event_ids,
                stamps.canonical_ticket_id,
            ) = identity
            if active_time_limit_s is not None:
                stamps.human_run_id = await _write_human_run_config(
                    stamps.canonical_ticket_id, active_time_limit_s
                )

        async def approver_alive() -> bool:
            return (await sandbox("world-controller").exec(_APPROVER_FRESH_CMD)).success

        await _wait(
            approver_alive,
            APPROVER_TIMEOUT_S,
            "approver never heartbeated after injection",
        )
        return state

    return solve


async def clear_world(state: TaskState) -> None:
    """Task cleanup: drop the harness-only stamps after scoring.

    A stale dispatch.json surviving an interrupted run charges the next episode
    a truck roll that never happened; CLAUDE.md handled this with a manual
    cleanup command.
    """
    await sandbox("world-controller").exec(
        [
            "rm",
            "-f",
            "/world/state.json",
            "/world/approvals.json",
            "/persona-state/dispatch.json",
        ]
    )
