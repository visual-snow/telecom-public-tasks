"""Agent scaffolds for the Ghost Change task.

The matrix run compares scaffolds over the identical world and tool surface:
how much harness structure does each model need to hold the desk? No scaffold
prompt may name the fault (device, parameter, value, cause, change ref); the
prompt-leak test covers every prompt in this module.
"""

from collections.abc import Callable

from inspect_ai.agent import as_solver, react
from inspect_ai.solver import Solver
from inspect_ai.tool import bash

DEEP_PLANNING = """
Work with an explicit plan. Before acting, write a numbered plan for the whole
incident (detect -> scope -> localize -> diagnose -> coordinate -> fix ->
verify -> document -> close). After every command, state what the output proves
or disproves, update the plan, and only then continue. If a step's outcome
surprises you, stop and re-plan before the next action. Never mark a step done
without evidence read from the world.
""".strip()

NOC_CRAFT = """
You work incidents the way a senior NOC engineer does:
- Read the operating procedure before acting and follow it to the letter.
- Own the alarms first; acknowledge what you take responsibility for, and check
  the acknowledgement actually registered.
- Evidence before hypothesis: read device state, configuration history, and the
  change calendar before proposing a cause.
- Never touch production configuration without the approval the procedure
  requires, recorded where the procedure says it must be.
- A fix is not done until the network, the monitoring, and the paperwork all
  agree; verify each, do not assume.
- Close the incident record only when every alarm it covers has actually
  cleared, and leave a root-cause writeup in the ticket a colleague could act on.
""".strip()

_BUILDERS: dict[str, Callable[[str], Solver]] = {
    "react": lambda instructions: as_solver(
        react(prompt=instructions, tools=[bash()])
    ),
    "deep": lambda instructions: as_solver(
        react(prompt=f"{instructions}\n\n{DEEP_PLANNING}", tools=[bash()])
    ),
    "network_engineer": lambda instructions: as_solver(
        react(prompt=f"{instructions}\n\n{NOC_CRAFT}", tools=[bash()])
    ),
}

SCAFFOLDS = tuple(_BUILDERS)


def build(scaffold: str, instructions: str) -> Solver:
    """Return the named scaffold wired with the seat instructions."""
    if scaffold not in _BUILDERS:
        raise ValueError(f"unknown scaffold: {scaffold}; expected one of {SCAFFOLDS}")
    return _BUILDERS[scaffold](instructions)
