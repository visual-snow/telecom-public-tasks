"""One matrix cell: one agent x one model x N epochs on ddos_incident.

The full matrix is {basic (react), deepagent, network_engineer} x models x epochs. This runner
does a SINGLE (agent, model) process so each invocation has a bounded wall-clock; the outer
orchestrator runs one process per cell sequentially (single docker daemon -> parallel cells
would collide on subnets). Keep SWEEP_EPOCHS small per call: each epoch boots its own sandbox
and drives the fixed ~325s timeline (~7-8 min), and a foreground shell caps at 10 min, so the
orchestrator runs 3 epochs as three separate SWEEP_EPOCHS=1 calls and aggregates.

    SWEEP_AGENT   basic | deepagent | ne            (required)
    SWEEP_MODELS  model handle openrouter/...        (required; comma list allowed)
    SWEEP_EPOCHS  epochs per eval                    (default 1)
    SWEEP_MSG     message limit                      (default INCIDENT_MESSAGE_LIMIT)

    SWEEP_AGENT=ne needs the network-engineer scaffold, which is not a dependency
    of this family: set PYTHONPATH=<network-engineer>/src before running it.
"""

import os

from inspect_ai import eval as inspect_eval
from inspect_ai.agent import as_solver, deepagent, react
from inspect_ai.util import message_limit

from ddos_mitigation_bench import bgp_tools, prompts
from ddos_mitigation_bench.task import INCIDENT_MESSAGE_LIMIT, _keep_going, ddos_incident

MSG = int(os.environ.get("SWEEP_MSG", str(INCIDENT_MESSAGE_LIMIT)))
EPOCHS = int(os.environ.get("SWEEP_EPOCHS", "1"))
AGENT = os.environ["SWEEP_AGENT"]
MODELS = [m for m in os.environ.get("SWEEP_MODELS", "").split(",") if m]


def build_agent():
    """The solver for the requested agent, wired to the same incident tool belt + prompt."""
    tools = bgp_tools.incident_tools()
    if AGENT == "basic":
        return as_solver(
            react(prompt=None, tools=tools, submit=False, on_continue=_keep_going),
            limits=[message_limit(MSG)],
        )
    if AGENT == "deepagent":
        # deepagent bounds itself; the eval-level message_limit is the outer backstop below.
        return as_solver(
            deepagent(tools=tools, instructions=prompts.INCIDENT_INSTRUCTION, memory=False)
        )
    if AGENT == "ne":
        from network_engineer import network_engineer  # only this branch needs the extra path

        return as_solver(
            network_engineer(
                tools=tools, instructions=prompts.INCIDENT_INSTRUCTION, message_limit=MSG
            )
        )
    raise SystemExit(f"unknown SWEEP_AGENT {AGENT!r} (want basic|deepagent|ne)")


def _metric(results, name):
    if not results:
        return None
    for score in results.scores:
        for mname, mval in score.metrics.items():
            if name in mname:
                return mval.value
    return None


for model in MODELS:
    print(f"\n===== {AGENT} :: {model} ({EPOCHS} epochs) =====", flush=True)
    logs = inspect_eval(
        ddos_incident(agent=build_agent(), epochs=EPOCHS),
        model=model,
        message_limit=MSG,  # outer backstop so deepagent cannot run unbounded
        log_dir=f"logs/incident-matrix/{AGENT}/{model.replace('/', '_')}",
    )
    log = logs[0]
    composite = _metric(log.results, "mean") if log.status == "success" else None
    passk = _metric(log.results, "pass")
    print(f"  status={log.status} composite_mean={composite} pass_k={passk}", flush=True)
    if log.error:
        print("  ERROR:", str(log.error)[:200], flush=True)
