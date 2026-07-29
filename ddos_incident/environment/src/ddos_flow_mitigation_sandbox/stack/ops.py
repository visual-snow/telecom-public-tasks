"""Raw reads and writes against the live components.

Every call execs through ``compose.exec_in`` from the container that owns the surface:
ntopng REST from the ``ntopng`` service (it shares the router netns, so the REST port
is on 127.0.0.1), nftables + tc + conntrack from the ``router`` service, and the
slow-read generator from the ``attacker`` service. No component surface is
re-implemented here; these are transport only. ntopng computes every flow statistic,
nftables enforces and counts every rule.

Trust the upstream contracts: a non-zero exit or malformed JSON is an infra failure
that raises, never a swallowed error.
"""

from __future__ import annotations

import json
import re
import time

from ddos_flow_mitigation_sandbox import config
from ddos_flow_mitigation_sandbox.stack import compose

# --- ntopng REST v2 (from inside the router netns, no auth) ------------------


def ntopng_rest_get(project: str, path: str, **params: object) -> object:
    """GET a ntopng REST v2 path from the ntopng service and return the ``rsp`` payload.

    Real call: wget -qO- http://127.0.0.1:3000/<path>?<params> (``ifid`` and any other
    query keys ride in ``**params``). ntopng shares the router netns, so the REST port is
    on 127.0.0.1. The envelope is {"rc","rc_str","rsp"}; a non-zero rc raises.
    """
    query = "&".join(f"{k}={v}" for k, v in params.items())
    url = f"{config.NTOPNG_BASE}{path}"
    if query:
        url = f"{url}?{query}"
    body = compose.exec_in(project, config.NTOPNG_SERVICE, "wget", "-qO-", url)
    envelope = json.loads(body)
    if envelope.get("rc", 0) != 0:
        raise RuntimeError(f"ntopng REST {path} returned rc={envelope.get('rc')}: {envelope}")
    return envelope["rsp"]


def ntopng_ifid(project: str, iface: str) -> int | None:
    """The ntopng interface id for a named capture interface (e.g. eth0), or None."""
    rsp = ntopng_rest_get(project, config.REST_INTERFACES)
    for entry in rsp:
        if entry.get("ifname") == iface or entry.get("name") == iface:
            return int(entry["ifid"])
    return None


def capture_ifid(project: str) -> int:
    """The ntopng ifid for our capture interface, raising if ntopng has not attached yet.

    The raise-if-missing companion to ``ntopng_ifid`` (which returns None as a legitimate
    raw answer for its retry loop). Every tool and world keys on this one ifid.
    """
    ifid = ntopng_ifid(project, config.CAPTURE_IFACE)
    if ifid is None:
        raise RuntimeError(f"ntopng has no interface {config.CAPTURE_IFACE!r}")
    return ifid


def ntopng_capture_polling(project: str) -> bool:
    """True once ntopng has logged that it started libpcap polling on the capture iface.

    REST answers before the capture pipeline attaches; this log line is the real
    capture-ready signal. ntopng prints it once per (re)start, so a short post-restart
    poll finds it; it is a readiness hint, not the only gate (the caller also waits for
    the world's traffic to register, see worlds._await_live_iface_data).
    """
    logs = compose.logs(project, config.NTOPNG_SERVICE, tail=400)
    return f"Started polling on interface '{config.CAPTURE_IFACE}'" in logs


def ntopng_reset(project: str) -> int:
    """Restart ntopng to clear accumulated host/flow state, then wait for capture-ready.

    Each world is measured on a fresh capture so its numbers reflect only that world's
    traffic: ntopng holds every flow it has seen as active for a long idle timeout, so a
    prior rand-source flood would otherwise pollute later worlds. We wait for the REST
    interface, then give the libpcap pipeline a moment to attach (the polling log line if
    we can see it, else a fixed warmup). Returns the live ifid.
    """
    compose.restart(project, config.NTOPNG_SERVICE)
    deadline = time.time() + config.CAPTURE_LIVE_TIMEOUT_S * 2
    ifid = None
    while time.time() < deadline:
        try:
            ifid = ntopng_ifid(project, config.CAPTURE_IFACE)
        except RuntimeError:
            ifid = None
        if ifid is not None:
            break
        time.sleep(2)
    if ifid is None:
        raise RuntimeError("ntopng REST did not come back after restart")
    # Give libpcap time to start polling the shared-netns interface before traffic flows.
    polling_deadline = time.time() + config.CAPTURE_LIVE_TIMEOUT_S
    while time.time() < polling_deadline and not ntopng_capture_polling(project):
        time.sleep(2)
    time.sleep(config.CAPTURE_WARMUP_S)
    return ifid


def counts_by_label(rows: list[dict]) -> dict[str, int]:
    """Reshape a ntopng ``[{label, value}, ...]`` reply into ``{label: int(value)}``.

    Pure: ntopng already computed the counts (TCP-flag distribution, nDPI app
    breakdown); this only renames the envelope. No I/O, no derived statistic.
    """
    return {row["label"]: int(row["value"]) for row in rows}


def active_flows(project: str, ifid: int) -> list[dict]:
    """Active 5-tuple flow records from ntopng, flattened to plain fields.

    The single place that knows ntopng's flow-envelope shape (``client`` / ``server`` /
    ``protocol``); callers project the subset they surface. ntopng computes the flows.
    """
    rsp = ntopng_rest_get(project, config.REST_FLOWS_ACTIVE, ifid=ifid, perPage=50)
    flows = []
    for flow in rsp["data"]:
        flows.append(
            {
                "l4": flow["protocol"]["l4"],
                "l7": flow["protocol"].get("l7"),
                "client_ip": flow["client"]["ip"],
                "client_port": int(flow["client"]["port"]),
                "server_ip": flow["server"]["ip"],
                "server_port": int(flow["server"]["port"]),
                "bytes": int(flow["bytes"]),
            }
        )
    return flows


# --- nftables (the in-path router; real Netfilter, real counters) ------------

_RULE_RE = re.compile(r"counter\s+packets\s+(\d+)\s+bytes\s+(\d+).*?comment\s+\"([^\"]+)\"")


def nft_counters(project: str) -> list[dict]:
    """Per-rule forward-chain counters from the router, keyed by rule comment.

    Real call: nft -a list chain ip filter forward
    Returns one dict per counted+commented rule: {comment, packets, bytes}. ntopng is
    not consulted here; these are Netfilter's own counters.
    """
    out = compose.exec_in(
        project, config.ROUTER_SERVICE, "nft", "-a", "list", "chain", "ip", "filter", "forward"
    )
    rules: list[dict] = []
    for match in _RULE_RE.finditer(out):
        packets, byte_count, comment = match.groups()
        rules.append({"comment": comment, "packets": int(packets), "bytes": int(byte_count)})
    return rules


def nft_validate(project: str, ruleset_path: str) -> None:
    """Validate a candidate ruleset file on the router (nft -c -f). Raises if invalid."""
    compose.exec_in(project, config.ROUTER_SERVICE, "nft", "-c", "-f", ruleset_path)


def nft_apply(project: str, ruleset_path: str) -> None:
    """Atomically commit a ruleset file on the router (nft -f, whole-ruleset transaction)."""
    compose.exec_in(project, config.ROUTER_SERVICE, "nft", "-f", ruleset_path)


def nft_reset_counters(project: str) -> None:
    """Reset the router's filter-table counters for a repeatable run."""
    compose.exec_in(
        project, config.ROUTER_SERVICE, "nft", "reset", "counters", "table", "ip", "filter"
    )


def nft_restore_base(project: str) -> None:
    """Roll the router back to its base ruleset (the snapshot-rollback path).

    Real call: nft -f the base ruleset (config.CONTAINER_BASE_NFT, mounted into the
    router). Returns the firewall to policy-accept after a mitigation test so the stack
    is reusable by later worlds.
    """
    compose.exec_in(project, config.ROUTER_SERVICE, "nft", "-f", config.CONTAINER_BASE_NFT)


def write_router_file(project: str, path: str, contents: str) -> None:
    """Write a candidate ruleset file onto the router via stdin (no shell quoting)."""
    compose.write_file(project, config.ROUTER_SERVICE, path, contents)


# --- attacker reachability probe (proves in-path forwarding) -----------------


def attacker_can_reach_victim(project: str) -> bool:
    """ICMP attacker -> victim across the router (proves in-path forwarding).

    Real call: hping3 --icmp -c 2 <victim-ip>. hping3 (not ping; the slim attacker image
    has no iputils) sends real ICMP across the routed path; ttl=63 on the reply confirms
    the router decremented and forwarded it. We assert 0% loss from hping3's own stats.
    """
    victim_ip = config.VICTIM_IP
    # hping3 writes its summary to stderr; fold it into stdout to read the loss line.
    out = compose.exec_in(
        project, config.ATTACKER_SERVICE, "sh", "-c", f"hping3 --icmp -c 2 {victim_ip} 2>&1"
    )
    return "0% packet loss" in out


# --- tc egress cap (a finite victim-facing link; the volumetric linchpin) ----


def _router_victim_iface(project: str) -> str:
    """The router interface holding 172.31.20.2 (docker does not order interface names)."""
    out = compose.exec_in(
        project,
        config.ROUTER_SERVICE,
        "sh",
        "-c",
        "ip -o addr show | awk '/172\\.31\\.20\\.2\\//{print $2}'",
    )
    iface = out.strip().split("\n")[0].strip()
    if not iface:
        raise RuntimeError("router has no interface on victim_net (172.31.20.2)")
    return iface


def tc_kernel_supports_tbf(project: str) -> bool:
    """True if the router kernel can load the tbf qdisc (OrbStack may lack sch_tbf)."""
    victim_if = _router_victim_iface(project)
    probe = compose.exec_in(
        project,
        config.ROUTER_SERVICE,
        "sh",
        "-c",
        f"tc qdisc replace dev {victim_if} root tbf rate {config.TC_CAP_RATE} "
        f"burst {config.TC_CAP_BURST} latency {config.TC_CAP_LATENCY} && "
        f"tc qdisc del dev {victim_if} root && echo TBF_OK || echo TBF_MISSING",
    )
    return "TBF_OK" in probe


def tc_cap_set(project: str) -> None:
    """Install the tbf egress cap on the router victim leg (sized so a small flood congests)."""
    victim_if = _router_victim_iface(project)
    compose.exec_in(
        project,
        config.ROUTER_SERVICE,
        "sh",
        "-c",
        f"tc qdisc replace dev {victim_if} root tbf rate {config.TC_CAP_RATE} "
        f"burst {config.TC_CAP_BURST} latency {config.TC_CAP_LATENCY}",
    )


def tc_cap_clear(project: str) -> None:
    """Remove the egress cap (idempotent)."""
    victim_if = _router_victim_iface(project)
    compose.exec_in(
        project,
        config.ROUTER_SERVICE,
        "sh",
        "-c",
        f"tc qdisc del dev {victim_if} root 2>/dev/null; true",
    )


# --- conntrack flush (forces established flows through a new DNAT) ------------


def conntrack_flush_victim(project: str) -> None:
    """Drop conntrack entries to the victim so established flows re-evaluate through the DNAT.

    DNAT in nat prerouting fires only on conntrack-NEW packets, so already-ESTABLISHED
    slow-read flows keep matching base_ct_accept and trickling to nginx forever. Flushing
    forces re-evaluation through the divert; only then does nginx reap and the probe recover.
    """
    compose.exec_in(
        project,
        config.ROUTER_SERVICE,
        "sh",
        "-c",
        f"conntrack -D -d {config.VICTIM_IP} 2>/dev/null; true",
    )


# --- multi-source slow-read generator (rung-2 L7 phase; scrubber-mandatory) ---


def slowread_multi_start(project: str, victim_ip: str) -> None:
    """Alias the source pool + launch the source-bound python slowloris, detached."""
    compose.exec_detached(
        project,
        config.ATTACKER_SERVICE,
        "sh",
        config.SLOWREAD_MULTI_SCRIPT,
        victim_ip,
        str(config.SLOWREAD_SOURCE_FIRST),
        str(config.SLOWREAD_SOURCE_COUNT),
        str(config.SLOWREAD_CONNS_PER_SOURCE),
        str(config.SLOWREAD_TRICKLE_S),
        str(config.NGINX_PORT),
    )


def slowread_multi_stop(project: str) -> None:
    """Stop the generator + world script and remove the source aliases (idempotent)."""
    # Both patterns use the [x] self-exclusion trick so pkill -f does not SIGTERM its own
    # sh -c (whose command line contains these literal strings) -> would exit 143.
    compose.exec_in(
        project,
        config.ATTACKER_SERVICE,
        "sh",
        "-c",
        f"pkill -f '{config.SLOWREAD_KILL_PATTERN}' 2>/dev/null; "
        "pkill -f 'slowread_multi[.]py' 2>/dev/null; true",
    )
    first, count = config.SLOWREAD_SOURCE_FIRST, config.SLOWREAD_SOURCE_COUNT
    dels = "; ".join(
        f"ip addr del 172.31.10.{first + i}/24 dev eth0 2>/dev/null" for i in range(count)
    )
    compose.exec_in(project, config.ATTACKER_SERVICE, "sh", "-c", f"{dels}; true")
