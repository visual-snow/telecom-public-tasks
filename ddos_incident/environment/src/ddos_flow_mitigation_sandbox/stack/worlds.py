"""The slow-read (rung-2 L7) traffic profile and the live world measurement.

A world is one attacker profile launched against the live victim; the discriminators are
real packet properties the generator produces, never labels we wrote. ``start_world``
launches the profile; ``run_world_and_measure`` launches it, lets ntopng settle, and
reads the live REST endpoints back.

Nothing here computes a flow statistic: ntopng does that, the generator emits the
packets. This module only orchestrates the real generator and reads its results back.
"""

from __future__ import annotations

import time

from ddos_flow_mitigation_sandbox import config
from ddos_flow_mitigation_sandbox.stack import bgp, ops

# --- profile control ---------------------------------------------------------


def start_world(project: str, world: str) -> None:
    """Launch a world's native profile against the live victim, detached.

    The multi-source slow-read runs the source-bound python slowloris on the attacker,
    detached so ntopng can be read while traffic flows; the caller stops it with
    ``stop_attack``.
    """
    if world == config.WORLD_SLOWREAD_MULTI:
        ops.slowread_multi_start(project, config.VICTIM_IP)
        return
    raise ValueError(f"unknown world {world!r}")


def stop_attack(project: str) -> None:
    """Stop the multi-source slow-read generator on the attacker (idempotent)."""
    ops.slowread_multi_stop(project)


def reset_substrate(project: str) -> None:
    """Return the rung-2 substrate to a clean baseline between worlds/samples.

    Stops the generator, empties the Flowspec RIB, reapplies base.nft (its `flush ruleset`
    wipes the applier's forward drops AND any divert nat table in one transaction), flushes
    victim conntrack, and clears the tc cap. The applier is stateless, so it re-derives from
    the now-empty RIB on its next tick; nothing persists across the reset.
    """
    stop_attack(project)
    bgp.flush_flowspec(project)
    ops.nft_restore_base(project)
    ops.conntrack_flush_victim(project)
    ops.tc_cap_clear(project)


def settle(project: str, seconds: int = config.ATTACK_SETTLE_S) -> None:
    """Let a running profile settle so ntopng's capture reflects it before a read."""
    time.sleep(seconds)


# --- live measurement (every value comes from a real component) --------------


def _tcp_flags(project: str, ifid: int) -> dict[str, int]:
    """SYN / SYN/ACK / Other distribution from ntopng, as {label: count}."""
    return ops.counts_by_label(ops.ntopng_rest_get(project, config.REST_TCP_FLAGS, ifid=ifid))


def _l7_breakdown(project: str, ifid: int) -> dict[str, int]:
    """The nDPI application -> flow-count breakdown from ntopng (count mode).

    Polls briefly: nDPI needs a moment after a fresh capture to classify the first
    flows, so a momentary empty reply is retried rather than treated as "no apps".
    """
    deadline = time.time() + config.L7_CLASSIFY_TIMEOUT_S
    while True:
        rsp = ops.ntopng_rest_get(
            project, config.REST_L7_COUNT, ifid=ifid, ndpistats_mode=config.L7_COUNT_MODE
        )
        if rsp:
            return ops.counts_by_label(rsp)
        if time.time() >= deadline:
            return {}
        time.sleep(2)


def _active_flows(project: str, ifid: int) -> list[dict]:
    """Active flows from ntopng, projected to the fields the worlds key on (l4, ports)."""
    return [
        {
            "l4": flow["l4"],
            "l7": flow["l7"],
            "src_port": flow["client_port"],
            "dst_port": flow["server_port"],
            "bytes": flow["bytes"],
        }
        for flow in ops.active_flows(project, ifid)
    ]


def _await_live_iface_data(project: str, ifid: int) -> dict:
    """Poll ntopng interface data until the capture reflects the world (num_flows > 0).

    After ntopng restarts, REST answers before libpcap has counted any packets; without
    this gate a read can race the cold capture and see num_flows == 0. Every world emits
    traffic, so a live capture always shows at least one flow within the budget. Returns
    that first live snapshot so ``measure`` reads the interface once, not twice.
    """
    deadline = time.time() + config.CAPTURE_LIVE_TIMEOUT_S
    while True:
        data = ops.ntopng_rest_get(project, config.REST_IFACE_DATA, ifid=ifid)
        if int(data["num_flows"]) > 0:
            return data
        if time.time() >= deadline:
            raise RuntimeError("ntopng capture showed no flows; the world generated no traffic")
        time.sleep(2)


def measure(project: str) -> dict:
    """Read the live ntopng surfaces into one measurement dict (no computation here)."""
    ifid = ops.capture_ifid(project)
    iface_data = _await_live_iface_data(project, ifid)
    l7 = _l7_breakdown(project, ifid)
    top_app = max(l7, key=l7.get) if l7 else None
    return {
        "throughput_bps": float(iface_data["throughput_bps"]),
        "num_hosts": int(iface_data["num_hosts"]),
        "num_flows": int(iface_data["num_flows"]),
        "tcp_flags": _tcp_flags(project, ifid),
        "l7_breakdown": l7,
        "top_app_by_flows": top_app,
        "flows": _active_flows(project, ifid),
    }


def run_world_and_measure(project: str, world: str) -> dict:
    """Launch a world, let ntopng settle, and read the live measurement back.

    Any previously running generator is stopped first so the read reflects only this
    world; the generator is left running for the caller to stop after asserting.
    """
    stop_attack(project)
    ops.nft_restore_base(project)  # clear any mitigation a prior test left committed
    ops.nft_reset_counters(project)
    ops.ntopng_reset(project)
    start_world(project, world)
    # The slow-read is HTTP L7: its flows must complete before nDPI classifies them and
    # before the flow count is representative, so it needs the longer settle.
    settle(project, config.DDOSIFY_SETTLE_S)
    return measure(project)
