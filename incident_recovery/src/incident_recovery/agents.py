"""Agent scaffolds for the Ghost Change task.

The matrix run compares scaffolds over the identical world and tool surface:
how much harness structure does each model need to hold the desk? react is the
plain loop and the roster default; deepagent is Inspect's batteries-included
agent, which changes the tool surface rather than the prompt. human is the
baseline arm: a person on the same seat, scored by the same scorer. No scaffold
prompt may name the fault (device, parameter, value, cause, change ref); the
prompt-leak test covers every prompt in this module.
"""

from collections.abc import Callable

from inspect_ai.agent import (
    AgentSubmit,
    as_solver,
    deepagent,
    general,
    human_cli,
    plan,
    react,
)
from inspect_ai.solver import Solver
from inspect_ai.tool import Tool, ToolError, bash, tool
from inspect_ai.util import store_as

from incident_recovery.scorer import GLPI_CLOSED, WorldStamps, glpi_get

HUMAN_BASHRC = r"""
unalias task 2>/dev/null || true
task() {
    case "${1:-}" in
        instructions|note)
            python3 /opt/human_agent/task.py "$@"
            ;;
        start|stop|status|submit|quit)
            printf '%s\n' 'Use the browser NOC seat controls for start, pause, status, submit, and abandon.'
            ;;
        *)
            printf '%s\n' 'Use the browser NOC seat controls. Terminal task commands allow only instructions and note.'
            ;;
    esac
}
""".strip()


@tool
def gated_submit() -> Tool:
    """Submit only after the bound incident ticket closes, or abandon explicitly.

    An errored submit call is not a submission, so the react loop continues;
    the episode precondition (close the P1 before submitting) becomes a hard
    gate instead of a prompt-only hope. ABANDON is the sole operator escape;
    TIMEOUT is reserved for the human-seat lifecycle.
    """

    async def execute(answer: str) -> str:
        """Submit an answer for evaluation, once the incident ticket is closed.

        Args:
            answer: Submitted answer
        """
        stamps = store_as(WorldStamps)
        if answer.casefold() == "abandon":
            stamps.end_reason = "abandoned"
            return answer
        ticket = await glpi_get(f"Ticket/{stamps.canonical_ticket_id}")
        if ticket is None or ticket.get("status") != GLPI_CLOSED:
            raise ToolError(
                "The incident ticket is not closed in GLPI; keep working the "
                "incident using the operational guidance and submit again "
                "once it is."
            )
        stamps.end_reason = "submitted"
        return answer

    return execute


def _react(prompt: str) -> Solver:
    # name="submit" so the model sees the tool the instructions name, not
    # "gated_submit".
    return as_solver(
        react(
            prompt=prompt,
            tools=[bash()],
            submit=AgentSubmit(name="submit", tool=gated_submit()),
        )
    )


_BUILDERS: dict[str, Callable[[str], Solver]] = {
    "react": _react,
    # Inspect's own deep agent, not a prompt variant: todo planning, memory, and
    # subagent delegation over the identical world and single bash tool. The
    # research subagent is dropped because the incident is answered from the
    # world, not the web, and web_search stays off for the same reason.
    # Not runnable against OpenAI models on inspect-ai 0.3.246: the subagent
    # dispatch tool declares an optional task_description, and OpenAI's strict
    # function-schema rule requires every property to appear in `required`
    # (invalid_function_parameters on tools[2]). agent_tool() appends it
    # unconditionally, so there is no way to keep subagents and satisfy the
    # provider; the gpt-5.6 arms sit out this comparison rather than run a
    # different scaffold from the rest.
    # plan() must carry bash explicitly: deepagent copies parent tools onto a
    # subagent only when its name is `general`, so a bare plan() gets read-only
    # file tools and cannot ground its plan in the routers or the consoles.
    "deepagent": lambda instructions: as_solver(
        deepagent(
            tools=[bash()],
            instructions=instructions,
            subagents=[plan(extra_tools=[bash()]), general()],
        )
    ),
    # Not a model at all: a person works the same world, fault, and scorer, so
    # model scores get a human baseline with no asterisk. The seat itself is a
    # browser console (profile-gated in environment/compose.yaml); this entry only wires Inspect's
    # human lifecycle behind it.
    #   answer=False          the world is the answer; the scorer reads GLPI,
    #                         the routers, and the world volume, never a string.
    #   bashrc=HUMAN_BASHRC   terminal `task` keeps instructions and note, and
    #                         redirects lifecycle verbs to the browser controls
    #                         so there is one authoritative clock.
    #   intermediate_scoring  off: `task score` would hand the person the rubric
    #                         the model has to infer.
    #   record_session        on: the shell transcript lands in the .eval log,
    #                         which is the point of a baseline.
    "human": lambda instructions: as_solver(
        human_cli(
            answer=False,
            bashrc=HUMAN_BASHRC,
            intermediate_scoring=False,
            record_session=True,
            instructions=instructions,
            user="root",
        )
    ),
}

SCAFFOLDS = tuple(_BUILDERS)
MODEL_SCAFFOLDS = tuple(scaffold for scaffold in SCAFFOLDS if scaffold != "human")


def build(scaffold: str, instructions: str) -> Solver:
    """Return the named scaffold wired with the seat instructions."""
    if scaffold not in _BUILDERS:
        raise ValueError(f"unknown scaffold: {scaffold}; expected one of {SCAFFOLDS}")
    return _BUILDERS[scaffold](instructions)
