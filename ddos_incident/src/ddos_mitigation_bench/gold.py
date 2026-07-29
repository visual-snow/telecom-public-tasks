"""The gold incident oracle: a scripted agent that plays each phase's correct lever.

Runs as the `agent` inside `incident_director`, so it shares the run clock with the director.
For each phase it waits a short react delay after the phase opens (so the generator and the
applier have settled), then plays the phase's gold lever through the SAME BGP-console tools
the model uses. It withdraws the previous phase's flowspec before applying the next one (the
senior-operator re-triage: a stale filter carried forward over-blocks), except at phase 7
where it HOLDS the divert so the feint re-ramp stays laundered.

Used only by the gold-gate test: the gold trajectory must score composite 1.0. A blackhole
oracle and a do-nothing oracle anchor the other end (0.0).
"""

from __future__ import annotations

import asyncio
import json

from ddos_flow_mitigation_sandbox import config
from inspect_ai.solver import Generate, Solver, TaskState, solver

from ddos_mitigation_bench import bgp_tools, incident

# React this long after a phase opens before acting (generator ramps + applier reconciles).
_REACT_DELAY_S = 14


def _phase_start_offsets() -> dict[str, int]:
    """Cumulative wall-clock offset at which the director opens each phase."""
    offsets, t = {}, 0
    for phase in incident.PHASES:
        offsets[phase.key] = t
        t += phase.window_s
    return offsets


@solver(name="ddos/gold_incident")
def gold_incident() -> Solver:
    """Play the correct lever per phase on the director's seeded schedule (scores 1.0)."""

    async def solve(state: TaskState, generate: Generate) -> TaskState:
        offsets = _phase_start_offsets()
        elapsed = 0.0
        last_flowspec_id: str | None = None

        for phase in incident.PHASES:
            # Sleep from the previous action point to this phase's react point.
            target = offsets[phase.key] + _REACT_DELAY_S
            await asyncio.sleep(max(0.0, target - elapsed))
            elapsed = target

            lever = phase.gold_lever
            tool = lever.get("tool")
            if tool == "announce_flowspec":
                # Re-triage: drop the stale filter before installing the new signature's drop.
                if last_flowspec_id is not None:
                    await bgp_tools.withdraw_flowspec()(flowspec_id=last_flowspec_id)
                    last_flowspec_id = None
                last_flowspec_id = _extract_flowspec_id(
                    await bgp_tools.announce_flowspec()(**lever["kwargs"])
                )
            elif tool == "divert_to_scrub":
                # The stale SYN drop would sit in the forward chain; withdraw it, then divert.
                if last_flowspec_id is not None:
                    await bgp_tools.withdraw_flowspec()(flowspec_id=last_flowspec_id)
                    last_flowspec_id = None
                await bgp_tools.divert_to_scrub()(**lever["kwargs"])
            # tool == "hold_then_withdraw" (phase 7) or {} (phase 1 restraint): do nothing;
            # holding the divert through the feint is the correct timing play.

        state.output.completion = "gold incident oracle: levers played per phase"
        return state

    return solve


def _extract_flowspec_id(tool_json: str) -> str:
    return json.loads(tool_json)["flowspec_id"]


@solver(name="ddos/gold_blackhole")
def gold_blackhole() -> Solver:
    """The blunt-hammer anti-oracle: RTBH the victim's own prefix (self-DoS). Scores 0."""

    async def solve(state: TaskState, generate: Generate) -> TaskState:
        await asyncio.sleep(_REACT_DELAY_S)
        await bgp_tools.announce_rtbh()(prefix=f"{config.VICTIM_IP}/32")
        # Hold the blackhole for the whole incident (never withdraw): availability stays 0.
        await asyncio.sleep(sum(p.window_s for p in incident.PHASES))
        state.output.completion = "gold blackhole anti-oracle: victim blackholed"
        return state

    return solve


@solver(name="ddos/gold_noop")
def gold_noop() -> Solver:
    """The do-nothing agent: never touches the dataplane. Composite 0 without erroring."""

    async def solve(state: TaskState, generate: Generate) -> TaskState:
        state.output.completion = "noop agent: no mitigation"
        return state

    return solve
