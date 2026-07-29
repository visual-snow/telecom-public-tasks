"""World preparation: converge, enable change-audit, inject the fault, gate.

Injection runs after boot-health so the agent never sees a pre-broken boot log. All
of this happens on harness surfaces (routers and world-controller), never on the
agent's seat, so the episode start is invisible to the agent.
"""

import asyncio
from collections.abc import Awaitable, Callable

from inspect_ai.solver import Generate, Solver, TaskState, solver
from inspect_ai.util import sandbox

from ghost_change.scorer import EXPECTED_FULL, ROUTERS, _full_neighbors

CONVERGE_TIMEOUT_S = 120
MANIFEST_TIMEOUT_S = 60
_POLL_S = 3


async def _exec_checked(service: str, cmd: list[str]) -> None:
    """Run a side-effecting harness command; fail fast on any error."""
    result = await sandbox(service).exec(cmd)
    if not result.success:
        raise RuntimeError(f"{service}: {' '.join(cmd)} failed\n{result.stderr}")


async def _wait(
    predicate: Callable[[], Awaitable[bool]], timeout_s: int, message: str
) -> None:
    deadline = asyncio.get_running_loop().time() + timeout_s
    while asyncio.get_running_loop().time() < deadline:
        if await predicate():
            return
        await asyncio.sleep(_POLL_S)
    raise RuntimeError(message)


@solver
def world_setup() -> Solver:
    """Converge the fabric, arm the change-audit log, then inject the fault."""

    async def solve(state: TaskState, generate: Generate) -> TaskState:
        async def converged() -> bool:
            return all(
                await _full_neighbors(r) == n for r, n in EXPECTED_FULL.items()
            )

        await _wait(
            converged, CONVERGE_TIMEOUT_S, "OSPF never converged before injection"
        )

        # Enable command accounting at runtime, before the fault, so every
        # config write the agent could make is captured. The injection's own
        # vtysh write IS logged; the scorer excludes it by timestamp (writes at
        # or before the injected_at stamp are ignored, and cli.py stamps
        # injected_at after the write). Not written to memory: golden config is
        # untouched.
        for router in ROUTERS:
            await _exec_checked(
                router, ["vtysh", "-c", "configure terminal", "-c", "log commands"]
            )

        await _exec_checked(
            "world-controller", ["lean-world", "inject", "ghost-change"]
        )

        async def adjacency_dropped() -> bool:
            return await _full_neighbors("agg-lon") < EXPECTED_FULL["agg-lon"]

        await _wait(
            adjacency_dropped,
            MANIFEST_TIMEOUT_S,
            "ghost-change never manifested: agg-dist adjacency still Full",
        )
        return state

    return solve
