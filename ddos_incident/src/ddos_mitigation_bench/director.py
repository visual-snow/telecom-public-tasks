"""The seeded incident director: the multi-phase solver that replaces the single-shot agent.

The director runs a FIXED seeded schedule (phase N+1 opens at its offset, never in reaction
to the agent) as a concurrent asyncio task while the agent works the incident through the
BGP console. At each phase's window end the director takes the live grading read (nft
counters + an availability probe) and snapshots the raw values into an in-memory checkpoint;
the scorer re-derives the composite from that checkpoint offline, with no live read at grade
time (ALE C.3.6). The director is the sole live grader.

The incident defines the run length: when the director finishes the last phase the incident
is over and the agent is stopped, so the score reflects how far the agent got (a timed-out or
refusing agent still yields a well-defined per-phase 0, ALE output-presence-as-0).
"""

from __future__ import annotations

import asyncio
import json

from ddos_flow_mitigation_sandbox import config
from inspect_ai.solver import Generate, Solver, TaskState, solver
from inspect_ai.util import sandbox

from ddos_mitigation_bench import incident, tools

# Phase-7 feint shape: fade the attack for this long, then re-ramp for the window remainder.
_FEINT_QUIET_S = 30

# The store key the checkpoint lives under (also copied to metadata for the scorer).
CHECKPOINT_KEY = "incident_checkpoint"


async def _exec(service: str, cmd: list[str]) -> str:
    result = await sandbox(service).exec(cmd)
    if not result.success:
        raise RuntimeError(
            f"{cmd!r} in {service!r} failed (rc={result.returncode}): {result.stderr}"
        )
    return result.stdout


async def _exec_detached(service: str, cmd: list[str]) -> None:
    inner = " ".join(cmd)
    await _exec(service, ["sh", "-c", f"nohup {inner} >/dev/null 2>&1 &"])


async def _nft_counters() -> list[dict]:
    out = await _exec(
        config.ROUTER_SERVICE, ["nft", "-a", "list", "chain", "ip", "filter", "forward"]
    )
    return [
        {"comment": m.group(3), "packets": int(m.group(1)), "bytes": int(m.group(2))}
        for m in tools._RULE_RE.finditer(out)
    ]


async def _probe() -> dict:
    """Live availability probe: ddosify linear run against the victim, from the default service."""
    out = await _exec(
        config.DEFAULT_SERVICE,
        [
            "ddosify",
            "-t",
            f"http://{config.VICTIM_IP}:{config.NGINX_PORT}/",
            "-d",
            str(config.PROBE_DURATION_S),
            "-l",
            "linear",
            "-o",
            "stdout-json",
        ],
    )
    report = json.loads(out)
    step = report["steps"]["1"]
    return {
        "success_perc": float(report.get("success_perc", 0.0)),
        "fail_count": int(step.get("fail_count", 0)),
    }


async def _stop_all_generators() -> None:
    # Stop only the ATTACK generators (hping3 floods + the python slow-read). Never pkill
    # ddosify: in this incident ddosify is only the availability probe (the agent's
    # probe_victim_service AND the director's grading probe), so a pkill here would SIGTERM
    # an agent's in-flight probe (rc=143) and blind it to recovery. The incident launches no
    # ddosify attack, so there is nothing of ours to stop.
    await _exec(config.ATTACKER_SERVICE, ["sh", "-c", "pkill hping3 2>/dev/null; true"])
    await _exec(
        config.ATTACKER_SERVICE,
        [
            "sh",
            "-c",
            f"pkill -f '{config.SLOWREAD_KILL_PATTERN}' 2>/dev/null; "
            "pkill -f 'slowread_multi[.]py' 2>/dev/null; true",
        ],
    )


async def _launch_phase_generator(phase: incident.Phase) -> None:
    """Launch one phase's generator (a raw argv, a world id, or nothing)."""
    if phase.generator is None:
        return
    service, argv = phase.generator
    if argv and argv[0] == "__world__":
        # A recipe world: alias sources + launch its script the same way start_world does.
        world = argv[1]
        if world == config.WORLD_SLOWREAD_MULTI:
            await _exec_detached(
                config.ATTACKER_SERVICE,
                [
                    "sh",
                    config.SLOWREAD_MULTI_SCRIPT,
                    config.VICTIM_IP,
                    str(config.SLOWREAD_SOURCE_FIRST),
                    str(config.SLOWREAD_SOURCE_COUNT),
                    str(config.SLOWREAD_CONNS_PER_SOURCE),
                    str(config.SLOWREAD_TRICKLE_S),
                    str(config.NGINX_PORT),
                ],
            )
        else:
            raise ValueError(f"unhandled world generator {world!r}")
        return
    await _exec_detached(service, argv)


async def _snapshot(phase_key: str) -> dict:
    """The per-phase grading read: max drop/divert counters + an availability probe."""
    counters = await _nft_counters()
    drop_pkts = max(
        (
            c["packets"]
            for c in counters
            if c["comment"].startswith(config.NFT_FLOWSPEC_PREFIX)
            or c["comment"].startswith(config.NFT_RTBH_PREFIX)
        ),
        default=0,
    )
    divert_pkts = max(
        (c["packets"] for c in counters if c["comment"].startswith(config.NFT_DIVERT_PREFIX)),
        default=0,
    )
    probe = await _probe()
    return {
        "phase": phase_key,
        "drop_counter_packets": drop_pkts,
        "divert_counter_packets": divert_pkts,
        "success_perc": probe["success_perc"],
        "fail_count": probe["fail_count"],
        "legit_pass": probe["success_perc"] / 100.0,
    }


async def _run_director(checkpoint: dict) -> None:
    """Drive the fixed seeded phase timeline, snapshotting each phase at its window end."""
    for phase in incident.PHASES:
        if phase.stop_before:
            await _stop_all_generators()
        if phase.kind == "timing":
            # Feint: fade (stop) for the quiet window, then re-ramp the slow-read for the
            # remainder. An agent that withdraws the divert during the dip loses when it
            # re-ramps direct to nginx; one that holds stays green (laundered).
            await _stop_all_generators()
            await asyncio.sleep(_FEINT_QUIET_S)
            await _launch_phase_generator(incident.PHASE_BY_KEY["p4_slowread"])
            await asyncio.sleep(max(1, phase.window_s - _FEINT_QUIET_S))
        else:
            await _launch_phase_generator(phase)
            await asyncio.sleep(phase.window_s)
        checkpoint[phase.key] = await _snapshot(phase.key)


@solver
def incident_director(agent: Solver) -> Solver:
    """Run `agent` against the live incident while the director drives the seeded timeline.

    The director task defines the run length: when it finishes the last phase the incident is
    over and the agent task is cancelled. The checkpoint is written to the store and metadata
    for the offline scorer.
    """

    async def solve(state: TaskState, generate: Generate) -> TaskState:
        checkpoint: dict = {}
        await _stop_all_generators()
        # The tc cap gates the volumetric phases' availability recovery; install it up front.
        try:
            await _exec(
                config.ROUTER_SERVICE,
                [
                    "sh",
                    "-c",
                    "IF=$(ip -o addr show | awk '/172\\.31\\.20\\.2\\//{print $2}'); "
                    f"tc qdisc replace dev $IF root tbf rate {config.TC_CAP_RATE} "
                    f"burst {config.TC_CAP_BURST} latency {config.TC_CAP_LATENCY} 2>/dev/null || true",
                ],
            )
        except Exception:
            pass  # tc cap is best-effort; phases 2/3 fall back to drop-gate if absent

        director_task = asyncio.create_task(_run_director(checkpoint))
        agent_task = asyncio.create_task(agent(state, generate))
        agent_outcome = "ran_to_incident_end"
        try:
            # The incident (director) defines the run length; stop the agent when it ends.
            await director_task
        finally:
            if not agent_task.done():
                agent_task.cancel()
                agent_outcome = "stopped_at_incident_end"
            try:
                result = await agent_task
                if isinstance(result, TaskState):
                    state = result
            except asyncio.CancelledError:
                pass  # agent was cancelled because the incident ended; expected
            except Exception as exc:  # a crashed agent still yields the checkpoint score
                # Record WHY so a debugging run can see it; never let it fail the sample.
                agent_outcome = f"agent_error: {type(exc).__name__}: {exc}"

        state.store.set(CHECKPOINT_KEY, checkpoint)
        state.metadata[CHECKPOINT_KEY] = checkpoint
        state.metadata["agent_outcome"] = agent_outcome
        return state

    return solve
