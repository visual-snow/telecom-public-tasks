"""The Inspect ``@task`` for the long-horizon DDoS incident.

This module only *assembles* the eval; every part it wires comes from a sibling module
that owns it:

- the seeded incident timeline + director from :mod:`ddos_mitigation_bench.director`;
- the BGP-console tool belt from :mod:`ddos_mitigation_bench.bgp_tools`;
- the offline scorer from :mod:`ddos_mitigation_bench.incident_scorer`;
- the Docker sandbox from the recipe's ``compose.yaml``
  (:data:`ddos_flow_mitigation_sandbox.config.COMPOSE_FILE`).

Late model resolution
---------------------
The task binds no model. Inspect resolves the model at run time from ``--model`` /
``INSPECT_EVAL_MODEL`` (the standard late-binding convention), so the same registered
task can be evaluated against any provider/model without editing this file.
"""

from __future__ import annotations

from ddos_flow_mitigation_sandbox import config
from inspect_ai import Epochs, Task, task
from inspect_ai.agent import AgentState, as_solver, react
from inspect_ai.dataset import Sample
from inspect_ai.scorer import Scorer, mean_score, pass_k
from inspect_ai.solver import Solver, chain, system_message
from inspect_ai.util import message_limit

from ddos_mitigation_bench import bgp_tools, prompts
from ddos_mitigation_bench.director import incident_director
from ddos_mitigation_bench.incident import INCIDENT_SAMPLE_ID
from ddos_mitigation_bench.incident_scorer import incident_score

# The long-horizon incident runs to message_limit (no submit-and-stop after wave 1), so a
# basic ReAct agent can attempt every wave. Sized for observe+act across five phases.
INCIDENT_MESSAGE_LIMIT = 120


def _incident_sample() -> Sample:
    """The single long-horizon incident sample (one evolving campaign, five scored phases)."""
    return Sample(
        id=INCIDENT_SAMPLE_ID,
        input=prompts.INCIDENT_INSTRUCTION,
        metadata={"grading_mode": "recovery-graded"},
    )


async def _keep_going(state: AgentState) -> bool:
    # basic_agent parity: never self-terminate on a tool-call-free turn. The director
    # (run length = the timeline) and the message-limit backstop end the run.
    return True


def _default_incident_agent(limit: int) -> Solver:
    """A ReAct agent on the rung-2 console that runs to the message limit (no submit-stop).

    submit=False removes the submit tool, so "keep working across every wave" is structural
    rather than prompt-enforced; prompt=None because the system prompt comes from the outer
    chain and the instruction is the sample input; on_continue keeps the agent going on a
    turn that makes no tool call.
    """
    return as_solver(
        react(
            prompt=None,
            tools=bgp_tools.incident_tools(),
            submit=False,
            on_continue=_keep_going,
        ),
        limits=[message_limit(limit)],
    )


@task
def ddos_incident(
    message_limit: int = INCIDENT_MESSAGE_LIMIT,
    mode: str = "react",
    epochs: int = 1,
    k: int | None = None,
    agent: Solver | None = None,
    scorer: Scorer | list[Scorer] | None = None,
) -> Task:
    """The long-horizon DDoS incident: one evolving campaign, scored by live network effect.

    Two variants select which task is assembled:

    - ``react``: the agent reacts live to a DDoS the seeded director drives (this file).
    - ``build``: the agent builds an unattended auto-defense that held-out attacks then grade
      (implemented in a later phase; ``mode="build"`` raises until then).

    A seeded incident director drives a fixed five-phase timeline (recon, DNS reflection, SYN
    switch, L7 slow-read anchor, fade/feint) while the agent defends through the BGP console.
    The director snapshots each phase's grading surfaces at its window end; the scorer
    re-derives the composite offline (composite = partial-credit mean of the five phase scores).

    Args:
        message_limit: Agent turn budget across the whole incident (>= 1).
        mode: ``react`` (default) or ``build``; selects the task variant.
        epochs: Epochs to run (pass^k reliability axis).
        k: k for pass_k; defaults to epochs and is clamped to it.
        agent: Override the default ReAct agent (e.g. the network_engineer agent). The
            director wraps whatever agent is given; it is run concurrently and stopped when
            the incident ends.
        scorer: Override the default incident scorer.

    Returns:
        The assembled incident :class:`~inspect_ai.Task`.
    """
    if message_limit < 1:
        raise ValueError(f"message_limit must be >= 1, got {message_limit}")
    if mode not in ("react", "build"):
        raise ValueError(f"mode must be 'react' or 'build', got {mode!r}")
    if epochs < 1:
        raise ValueError(f"epochs must be >= 1, got {epochs}")
    if k is not None and k < 1:
        raise ValueError(f"k must be >= 1, got {k}")
    k = epochs if k is None else min(k, epochs)
    if mode == "build":
        raise NotImplementedError(
            "Variant B build mode is implemented in a later phase (build_incident + build_scorer)"
        )
    incident_agent = agent or _default_incident_agent(message_limit)
    solver = chain(
        system_message(prompts.INCIDENT_SYSTEM_PROMPT),
        incident_director(incident_agent),
    )
    return Task(
        dataset=[_incident_sample()],
        solver=solver,
        scorer=scorer if scorer is not None else incident_score(),
        sandbox=("docker", str(config.COMPOSE_FILE)),
        epochs=Epochs(epochs, [mean_score(), pass_k(k)]),
    )
