"""Announce/withdraw BGP Flowspec + RTBH into the router's gobgpd RIB (rung-2 levers).

Every call shells the `gobgp` CLI inside the router service via compose.exec_in; the applier
(topology/router/flowspec_applier.py) renders the RIB into nft. These are transport only: no
rule is enforced here, gobgpd holds the announcement and nftables enforces it. The eval-layer
agent tools (Plan 2) wrap these same gobgp calls as Inspect tools with strict schemas.

Match components are passed as argv tokens (not a shell string) so `packet-length >=1400`
cannot be misread as a shell redirect. The non-"any" convention: a component set to "any" is
omitted, matching the strict-schema agent tools that pass "any" for unconstrained fields.
"""

from __future__ import annotations

from ddos_flow_mitigation_sandbox import config
from ddos_flow_mitigation_sandbox.stack import compose, ops


def _flowspec_match_tokens(
    dst_prefix: str,
    src_prefix: str,
    ip_proto: str,
    dst_port: str,
    src_port: str,
    tcp_flags: str,
    packet_length: str,
) -> list[str]:
    """Build the `gobgp` Flowspec match argv from the non-"any" components."""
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


def announce_flowspec(
    project: str,
    *,
    dst_prefix: str = "any",
    src_prefix: str = "any",
    ip_proto: str = "any",
    dst_port: str = "any",
    src_port: str = "any",
    tcp_flags: str = "any",
    packet_length: str = "any",
    action_type: str = "discard",
    rate_bytes_per_sec: str = "any",
) -> str:
    """Announce a Flowspec rule; return the match token string (its stable id for withdraw)."""
    match = _flowspec_match_tokens(
        dst_prefix, src_prefix, ip_proto, dst_port, src_port, tcp_flags, packet_length
    )
    if action_type == "discard":
        action = ["discard"]
    else:
        action = ["rate-limit", str(rate_bytes_per_sec)]
    compose.exec_in(
        project,
        config.ROUTER_SERVICE,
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
    )
    return " ".join(match)


def withdraw_flowspec(project: str, match: str) -> None:
    """Withdraw a Flowspec rule by its byte-identical canonical match (gobgp#1483 note)."""
    compose.exec_in(
        project,
        config.ROUTER_SERVICE,
        "gobgp",
        "global",
        "rib",
        "-a",
        "ipv4-flowspec",
        "del",
        "match",
        *match.split(),
    )


def announce_rtbh(project: str, prefix: str) -> str:
    """Announce a destination RTBH (unicast + BLACKHOLE community); return the prefix id."""
    compose.exec_in(
        project,
        config.ROUTER_SERVICE,
        "gobgp",
        "global",
        "rib",
        "add",
        prefix,
        "nexthop",
        config.RTBH_NEXTHOP,
        "community",
        config.RTBH_COMMUNITY,
    )
    return prefix


def withdraw_rtbh(project: str, prefix: str) -> None:
    compose.exec_in(project, config.ROUTER_SERVICE, "gobgp", "global", "rib", "del", prefix)


def flush_flowspec(project: str) -> None:
    """Clear the whole ipv4-flowspec RIB (the gobgp#1483 tcp-flags-withdraw fallback)."""
    compose.exec_in(
        project,
        config.ROUTER_SERVICE,
        "sh",
        "-c",
        "gobgp global rib -a ipv4-flowspec del all 2>/dev/null || true",
    )


def show_flowspec_rib(project: str) -> str:
    """The raw ipv4-flowspec RIB text (lets a caller confirm what is announced)."""
    return compose.exec_in(
        project,
        config.ROUTER_SERVICE,
        "sh",
        "-c",
        "gobgp global rib -a ipv4-flowspec 2>/dev/null || true",
    )


# --- scrub diversion (applier-adjacent nft convention, not a standard Flowspec action) ---


def divert_to_scrub(project: str, prefix: str) -> str:
    """Divert victim HTTP to the scrubber: DNAT + a forward-chain counter + conntrack flush.

    Renders a nat DNAT (victim:80 -> scrubber:80) with a return masquerade, plus a counting
    rule in the forward chain the scorer reads (divert_scrub_<key>), then flushes conntrack so
    established slow-read flows re-evaluate through the DNAT. Returns the prefix as the id.
    """
    key = prefix.replace("/", "_").replace(".", "-")
    script = (
        "nft add table ip nat 2>/dev/null; "
        "nft 'add chain ip nat prerouting {type nat hook prerouting priority -100;}' 2>/dev/null; "
        "nft 'add chain ip nat postrouting {type nat hook postrouting priority 100;}' 2>/dev/null; "
        # Exclude the scrubber's own source: its re-originated backend request to nginx
        # traverses the router too, and without this it would DNAT back to the scrubber and
        # loop forever (the launder path never reaches nginx, so the victim never recovers).
        # Return-leg SNAT (masquerade): the scrubber's re-originated reply must come back
        # through this router to be un-DNATed, so we source-NAT diverted traffic to the
        # router's scrub-leg IP (the standard scrubber return path). haproxy's per-source
        # cap is removed to suit this (see haproxy.cfg); the http-request timeout launders.
        f"nft add rule ip nat prerouting ip saddr != {config.SCRUBBER_IP} "
        f"ip daddr {config.VICTIM_IP} tcp dport {config.NGINX_PORT} "
        f'counter dnat to {config.SCRUBBER_IP}:{config.NGINX_PORT} comment "divert_dnat_{key}"; '
        f"nft add rule ip nat postrouting ip daddr {config.SCRUBBER_IP} "
        f'tcp dport {config.NGINX_PORT} counter masquerade comment "divert_snat_{key}"; '
        f"nft insert rule ip filter forward index 0 ip daddr {config.SCRUBBER_IP} "
        f'tcp dport {config.NGINX_PORT} counter comment "{config.NFT_DIVERT_PREFIX}{key}"'
    )
    compose.exec_in(project, config.ROUTER_SERVICE, "sh", "-c", script)
    ops.conntrack_flush_victim(project)
    return prefix


def withdraw_diversion(project: str, prefix: str) -> None:
    """Remove the divert (DNAT + SNAT + forward counter) and flush conntrack back to direct."""
    key = prefix.replace("/", "_").replace(".", "-")
    script = (
        "nft -a list table ip nat 2>/dev/null | "
        f"awk '/divert_(dnat|snat)_{key} /{{print $NF}}' | "
        "while read h; do nft delete rule ip nat prerouting handle $h 2>/dev/null; "
        "nft delete rule ip nat postrouting handle $h 2>/dev/null; done; "
        "nft -a list chain ip filter forward | "
        f"awk '/{config.NFT_DIVERT_PREFIX}{key} /{{print $NF}}' | "
        "while read h; do nft delete rule ip filter forward handle $h 2>/dev/null; done; true"
    )
    compose.exec_in(project, config.ROUTER_SERVICE, "sh", "-c", script)
    ops.conntrack_flush_victim(project)
