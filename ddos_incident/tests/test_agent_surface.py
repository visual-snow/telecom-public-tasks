"""Docker-free assertion on the rung-2 agent tool surface after the read-wrapper swap.

The four correlated flow-read wrappers are gone; the agent reads the world itself from a
real operator bash seat. This pins that surface: the seat, the probe, the mitigation-status
read, and the six BGP levers are wired; none of the removed wrappers are.
"""

from __future__ import annotations

from inspect_ai._util.registry import registry_info

from ddos_mitigation_bench import bgp_tools


def _names(objs):
    # registry names are namespaced ("ddos_mitigation_bench/operator_seat"); take the leaf.
    return {registry_info(o).name.split("/")[-1] for o in objs}


def test_operator_seat_replaces_flow_read_wrappers():
    wired = _names(bgp_tools.incident_tools())
    expected = {
        "operator_seat",
        "probe_victim_service",
        "list_active_mitigations",
        "announce_flowspec",
        "withdraw_flowspec",
        "announce_rtbh",
        "withdraw_rtbh",
        "divert_to_scrub",
        "withdraw_diversion",
    }
    assert expected <= wired
    removed = {
        "query_flow_records",
        "get_flow_summary",
        "list_top_talkers",
        "get_realtime_flow_stats",
    }
    assert removed.isdisjoint(wired)


if __name__ == "__main__":
    import sys

    import pytest

    sys.exit(pytest.main([__file__, "-v"]))
