"""Rowter-owned helpers for runtime scripted simulations."""

from __future__ import annotations

from rowter._agent.harness import RowterEngine
from rowter._agent.scripted_chat_model import make_sim_agent

ROWTER_SIM_TRACE_PACKAGE = "rowter.sim_traces"


def make_rowter_sim_agent(fixture_name: str) -> RowterEngine:
    """Build a scripted agent from the rowter-owned sim trace package."""
    return make_sim_agent(fixture_name, fixture_package=ROWTER_SIM_TRACE_PACKAGE)
