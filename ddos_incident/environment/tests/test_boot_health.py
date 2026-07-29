"""Docker-required boot health: the real arm64 stack boots, ntopng REST answers live,
the router forwards attacker -> victim across the two segments, and the base nftables
forward ruleset is committed with a real counter.

These run against real containers (ntopng + redis + nginx + the nftables router +
hping3). The base ruleset is policy-accept with no drops by design: the attack must
reach the victim before the agent mitigates, so the named drop counters appear only
after the agent applies its mitigation ruleset (asserted in the tool tests), not here.
"""

from __future__ import annotations

import pytest

from ddos_flow_mitigation_sandbox import config
from ddos_flow_mitigation_sandbox.stack import ops

pytestmark = pytest.mark.docker


def test_stack_boots_and_ntopng_rest_is_live(ddos_stack: str) -> None:
    ifid = ops.ntopng_ifid(ddos_stack, config.CAPTURE_IFACE)
    assert ifid is not None
    data = ops.ntopng_rest_get(ddos_stack, config.REST_IFACE_DATA, ifid=ifid)
    assert "num_hosts" in data and "throughput_bps" in data


def test_router_forwards_attacker_to_victim_net(ddos_stack: str) -> None:
    # ICMP attacker -> victim crosses the router (proves in-path forwarding across the
    # two docker segments). Real ping over the routed path, not a simulation.
    assert ops.attacker_can_reach_victim(ddos_stack)


def test_nft_base_ruleset_committed_with_counter(ddos_stack: str) -> None:
    # Base ruleset is committed with a real counter; no drop rules yet (degrade-first).
    rules = ops.nft_counters(ddos_stack)
    comments = {r["comment"] for r in rules}
    assert "base_ct_accept" in comments
    assert not any(c.startswith("drop_") for c in comments)
