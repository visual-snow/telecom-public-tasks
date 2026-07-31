"""Deepagent scaffold for the react-vs-deepagent matrix.

Passed via ``--solver`` so the task's committed react-only contract stays
untouched; the scaffold is an experiment condition, not part of the eval.
"""

from __future__ import annotations

import sys
from pathlib import Path

from inspect_ai.agent import as_solver, deepagent
from inspect_ai.solver import Solver, solver
from inspect_ai.tool import bash, python

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from network_deployment.task import build_prompt  # noqa: E402


@solver
def deepagent_scaffold() -> Solver:
    return as_solver(
        deepagent(
            tools=[bash(timeout=300), python(timeout=300)],
            submit=True,
            instructions=build_prompt(),
            on_continue="Finish the files, create /config/READY, then submit.",
        )
    )
