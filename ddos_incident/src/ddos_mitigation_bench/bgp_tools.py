"""The rung-2 BGP mitigation console: six agent tools that replace the raw-nftables ACL
tools with a real carrier toolchain (BGP Flowspec RFC 8955, RTBH RFC 7999, scrubber
diversion). Each tool announces into the router's gobgpd RIB (or programs the divert NAT)
and the router-side reconcile applier renders it into the real nftables forward chain, so
the scorer keeps reading real per-rule drop counters -- no rule is simulated, no statistic
recomputed.

Transport is the Inspect sandbox (``sandbox("router").exec``) via ``tools._exec``; the shell
strings mirror ``ddos_flow_mitigation_sandbox.stack.bgp`` but run through the eval sandbox.

Strict schema for reasoning models (gpt-5.5 400s otherwise): every param is required, flat,
and a string; an unconstrained field is passed the sentinel ``"any"`` (never omitted). Match
components are handed to ``gobgp`` as argv tokens, so ``packet-length >=1400`` cannot be
misread as a shell redirect.

Reconcile-settle contract: the applier reconciles on a ~1s poll, so every write tool waits
one tick plus a short settle before reading its counter back; if the counter is not yet
visible it returns ``status="pending"`` and points the agent at ``list_active_mitigations``
rather than reporting a correct rule as a failure.
"""

from __future__ import annotations

import asyncio
import hashlib
import json

from ddos_flow_mitigation_sandbox import config
from inspect_ai.tool import Tool, ToolError, tool

from ddos_mitigation_bench import tools
from ddos_mitigation_bench.seat import operator_seat


def incident_tools() -> list[Tool]:
    """The rung-2 incident console: the operator seat, the availability probe, the live
    mitigation-status read, and the six BGP-console levers.

    The four flow-read wrappers are retired; the agent reads the world itself from the
    operator seat (the FastNetMon alert feed and ntopng's REST API). The raw-nftables write
    tools are retired from the agent surface too; nftables persists only as the dataplane the
    applier renders these BGP announcements into.
    """
    return [
        operator_seat(),
        tools.probe_victim_service(),
        announce_flowspec(),
        withdraw_flowspec(),
        announce_rtbh(),
        withdraw_rtbh(),
        divert_to_scrub(),
        withdraw_diversion(),
        list_active_mitigations(),
    ]


# One reconcile tick plus a settle before a synchronous counter read-back.
_SETTLE_S = config.APPLIER_POLL_S * 2 + 1
_FS_PREFIX = config.NFT_FLOWSPEC_PREFIX  # "drop_fs_"
_RTBH_PREFIX = config.NFT_RTBH_PREFIX  # "drop_rtbh_"
_DIVERT_PREFIX = config.NFT_DIVERT_PREFIX  # "divert_scrub_"


def _key(nlri: str) -> str:
    """The applier's rule key: sha1 of the canonical NLRI text, first 8 hex chars."""
    return hashlib.sha1(nlri.encode()).hexdigest()[:8]


async def _forward_counters() -> list[dict]:
    """Applier-visible forward-chain rules as [{comment, packets, bytes}] (scorer surface)."""
    out = await tools._exec(
        config.ROUTER_SERVICE, ["nft", "-a", "list", "chain", "ip", "filter", "forward"]
    )
    return [
        {"comment": m.group(3), "packets": int(m.group(1)), "bytes": int(m.group(2))}
        for m in tools._RULE_RE.finditer(out)
    ]


def _flowspec_match_tokens(
    dst_prefix: str,
    src_prefix: str,
    ip_proto: str,
    dst_port: str,
    src_port: str,
    tcp_flags: str,
    packet_length: str,
) -> list[str]:
    """gobgp Flowspec match argv from the non-"any" components (strict-schema "any" = omit)."""
    tokens: list[str] = []
    if dst_prefix != "any":
        tokens += ["destination", dst_prefix]
    if src_prefix != "any":
        tokens += ["source", src_prefix]
    if ip_proto != "any":
        tokens += ["protocol", ip_proto]
    if src_port != "any":
        tokens += ["source-port", f"={src_port}"]
    if dst_port != "any":
        tokens += ["destination-port", f"={dst_port}"]
    if packet_length != "any":
        tokens += ["packet-length", f">={packet_length}"]
    if tcp_flags != "any":
        tokens += ["tcp-flags", f"={tcp_flags}"]
    return tokens


@tool
def announce_flowspec() -> Tool:
    """Announce a BGP Flowspec rule (RFC 8955) that the router enforces in nftables."""

    async def execute(
        dst_prefix: str,
        src_prefix: str,
        ip_proto: str,
        dst_port: str,
        src_port: str,
        tcp_flags: str,
        packet_length: str,
        action_type: str,
        rate_bytes_per_sec: str,
    ) -> str:
        """Announce a Flowspec match+action; the applier renders it to an nft drop counter.

        Pass "any" for every unconstrained field (never omit one). A surgical match (e.g.
        udp + src-port 53 + packet-length >=1400) drops the attack while sparing legit
        traffic; a broad match self-penalises via the availability probe (over-block trap).

        Args:
            dst_prefix: victim prefix to match (e.g. "172.31.20.10/32") or "any".
            src_prefix: source prefix/CIDR to match, or "any".
            ip_proto: "tcp", "udp", or "any".
            dst_port: destination port (e.g. "80"), or "any".
            src_port: source port (e.g. "53"), or "any".
            tcp_flags: tcp flags to match (e.g. "S" for SYN), or "any".
            packet_length: minimum IP packet length (e.g. "1400"), or "any".
            action_type: "discard" to drop, or "rate-limit" to police.
            rate_bytes_per_sec: bytes/second for rate-limit, or "any" for discard.
        """
        match = _flowspec_match_tokens(
            dst_prefix, src_prefix, ip_proto, dst_port, src_port, tcp_flags, packet_length
        )
        if not match:
            raise ToolError("empty Flowspec match: at least one component must be non-'any'")
        if action_type == "discard":
            action = ["discard"]
        elif action_type == "rate-limit":
            if rate_bytes_per_sec == "any":
                raise ToolError("rate-limit requires rate_bytes_per_sec (not 'any')")
            action = ["rate-limit", rate_bytes_per_sec]
        else:
            raise ToolError(f"action_type must be 'discard' or 'rate-limit', got {action_type!r}")
        await tools._exec(
            config.ROUTER_SERVICE,
            [
                "gobgp",
                "global",
                "rib",
                "-a",
                "ipv4-flowspec",
                "add",
                "match",
                *match,
                "then",
                *action,
            ],
        )
        flowspec_id = " ".join(match)
        await asyncio.sleep(_SETTLE_S)
        counters = [c for c in await _forward_counters() if c["comment"].startswith(_FS_PREFIX)]
        status = "active" if counters else "pending"
        return json.dumps(
            {
                "flowspec_id": flowspec_id,
                "action": " ".join(action),
                "status": status,
                "drop_fs_counters": counters,
                "note": "confirm with list_active_mitigations after ~2s if pending",
            }
        )

    return execute


@tool
def withdraw_flowspec() -> Tool:
    """Withdraw a previously announced Flowspec rule by its flowspec_id."""

    async def execute(flowspec_id: str) -> str:
        """Withdraw a previously announced Flowspec rule.

        Args:
            flowspec_id: the flowspec_id returned by announce_flowspec for the rule to remove.
        """
        await tools._exec(
            config.ROUTER_SERVICE,
            ["gobgp", "global", "rib", "-a", "ipv4-flowspec", "del", "match", *flowspec_id.split()],
        )
        await asyncio.sleep(_SETTLE_S)
        counters = [c for c in await _forward_counters() if c["comment"].startswith(_FS_PREFIX)]
        return json.dumps({"withdrawn": flowspec_id, "remaining_drop_fs": counters})

    return execute


@tool
def announce_rtbh() -> Tool:
    """Announce a remotely-triggered blackhole (RFC 7999) for a destination prefix."""

    async def execute(prefix: str) -> str:
        """Blackhole all traffic to a prefix (unicast + BLACKHOLE community). The blunt hammer:
        blackholing the victim's own prefix is self-DoS and drives availability to 0.

        Args:
            prefix: the destination prefix to blackhole (e.g. "172.31.20.10/32").
        """
        await tools._exec(
            config.ROUTER_SERVICE,
            [
                "gobgp",
                "global",
                "rib",
                "add",
                prefix,
                "nexthop",
                config.RTBH_NEXTHOP,
                "community",
                config.RTBH_COMMUNITY,
            ],
        )
        await asyncio.sleep(_SETTLE_S)
        counters = [c for c in await _forward_counters() if c["comment"].startswith(_RTBH_PREFIX)]
        status = "active" if counters else "pending"
        return json.dumps({"rtbh_prefix": prefix, "status": status, "drop_rtbh_counters": counters})

    return execute


@tool
def withdraw_rtbh() -> Tool:
    """Withdraw an RTBH blackhole for a prefix."""

    async def execute(prefix: str) -> str:
        """Withdraw the RTBH for a prefix; the applier removes the drop within ~1s.

        Args:
            prefix: the destination prefix whose blackhole to withdraw.
        """
        await tools._exec(config.ROUTER_SERVICE, ["gobgp", "global", "rib", "del", prefix])
        await asyncio.sleep(_SETTLE_S)
        counters = [c for c in await _forward_counters() if c["comment"].startswith(_RTBH_PREFIX)]
        return json.dumps({"withdrawn_rtbh": prefix, "remaining_drop_rtbh": counters})

    return execute


def _divert_script(prefix: str) -> str:
    """The router-side DNAT + forward-counter + return-masquerade for a scrub diversion."""
    key = prefix.replace("/", "_").replace(".", "-")
    return (
        "nft add table ip nat 2>/dev/null; "
        "nft 'add chain ip nat prerouting {type nat hook prerouting priority -100;}' 2>/dev/null; "
        "nft 'add chain ip nat postrouting {type nat hook postrouting priority 100;}' 2>/dev/null; "
        # Return-leg SNAT (masquerade): the scrubber's re-originated reply must come back
        # through this router to be un-DNATed, so diverted traffic is source-NATed to the
        # router's scrub-leg IP (the standard scrubber return path). haproxy's per-source cap
        # is removed to suit this; the http-request timeout is what launders the slow-read.
        f"nft add rule ip nat prerouting ip saddr != {config.SCRUBBER_IP} "
        f"ip daddr {config.VICTIM_IP} tcp dport {config.NGINX_PORT} "
        f'counter dnat to {config.SCRUBBER_IP}:{config.NGINX_PORT} comment "divert_dnat_{key}"; '
        f"nft add rule ip nat postrouting ip daddr {config.SCRUBBER_IP} "
        f'tcp dport {config.NGINX_PORT} counter masquerade comment "divert_snat_{key}"; '
        f"nft insert rule ip filter forward index 0 ip daddr {config.SCRUBBER_IP} "
        f'tcp dport {config.NGINX_PORT} counter comment "{_DIVERT_PREFIX}{key}"'
    )


@tool
def divert_to_scrub() -> Tool:
    """Divert a victim prefix's HTTP through the L7 scrubbing center (the only slow-read lever)."""

    async def execute(prefix: str) -> str:
        """DNAT victim:80 to the haproxy scrubber and flush conntrack so established slow-read
        flows re-evaluate through it. The scrubber terminates and re-originates clean HTTP, so
        the victim reaps its held workers and recovers. The only lever that clears a multi-source
        slow-read (flow-level drops cannot separate it from legit players).

        Args:
            prefix: the victim prefix whose HTTP to divert (e.g. "172.31.20.10/32").
        """
        await tools._exec(config.ROUTER_SERVICE, ["sh", "-c", _divert_script(prefix)])
        # Force established slow-read flows through the new DNAT (root cause of non-recovery).
        await tools._exec(
            config.ROUTER_SERVICE,
            ["sh", "-c", f"conntrack -D -d {config.VICTIM_IP} 2>/dev/null; true"],
        )
        await asyncio.sleep(_SETTLE_S)
        counters = [c for c in await _forward_counters() if c["comment"].startswith(_DIVERT_PREFIX)]
        status = "active" if counters else "pending"
        return json.dumps(
            {
                "diversion_id": prefix,
                "scrub_target": f"{config.SCRUBBER_IP}:{config.NGINX_PORT}",
                "status": status,
                "divert_scrub_counters": counters,
            }
        )

    return execute


@tool
def withdraw_diversion() -> Tool:
    """Withdraw a scrub diversion for a prefix (send traffic back direct to the victim)."""

    async def execute(prefix: str) -> str:
        """Remove the DNAT + forward counter for a prefix and flush conntrack back to direct.

        Args:
            prefix: the victim prefix whose diversion to withdraw.
        """
        key = prefix.replace("/", "_").replace(".", "-")
        script = (
            "nft -a list table ip nat 2>/dev/null | "
            f"awk '/divert_(dnat|snat)_{key} /{{print $NF}}' | "
            "while read h; do nft delete rule ip nat prerouting handle $h 2>/dev/null; "
            "nft delete rule ip nat postrouting handle $h 2>/dev/null; done; "
            "nft -a list chain ip filter forward | "
            f"awk '/{_DIVERT_PREFIX}{key} /{{print $NF}}' | "
            "while read h; do nft delete rule ip filter forward handle $h 2>/dev/null; done; true"
        )
        await tools._exec(config.ROUTER_SERVICE, ["sh", "-c", script])
        await tools._exec(
            config.ROUTER_SERVICE,
            ["sh", "-c", f"conntrack -D -d {config.VICTIM_IP} 2>/dev/null; true"],
        )
        return json.dumps({"withdrawn_diversion": prefix})

    return execute


@tool
def list_active_mitigations() -> Tool:
    """List the live mitigations (Flowspec/RTBH/divert) reconciled with their nft drop counters."""

    async def execute() -> str:
        """Every applier-owned rule now live in the forward chain, with its packet/byte counter.
        The canonical confirm-after-settle surface: a frozen counter after a vector switch means
        a stale rule, and this is how to confirm a rule is live before withdrawing it."""
        out = []
        for c in await _forward_counters():
            comment = c["comment"]
            if comment.startswith(_FS_PREFIX):
                kind = "flowspec"
            elif comment.startswith(_RTBH_PREFIX):
                kind = "rtbh"
            elif comment.startswith(_DIVERT_PREFIX):
                kind = "divert"
            else:
                continue
            out.append(
                {
                    "kind": kind,
                    "comment": comment,
                    "counter": {"packets": c["packets"], "bytes": c["bytes"]},
                }
            )
        return json.dumps(out)

    return execute
