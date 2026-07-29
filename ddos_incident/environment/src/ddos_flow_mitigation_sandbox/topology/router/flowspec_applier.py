#!/usr/bin/env python3
"""Reconcile the GoBGP RIB into nftables forward-chain rules (rung-2 enforcement).

Poll `gobgp -j global rib` every POLL_S, render each Flowspec path (RFC 8955) and each
RTBH unicast path carrying the BLACKHOLE community (RFC 7999) into an nft match+action,
and reconcile against the applier-owned rules in `table ip filter chain forward` (found by
comment prefix). Desired-not-present -> `nft insert ... index 0` (ahead of base_ct_accept);
present-not-desired -> `nft delete rule ... handle N`. Stateless: the key lives in the
comment, so a restart re-derives everything. Never `flush ruleset` (that wipes
base_ct_accept and is incompatible with a live reconcile loop).

Schema verified against gobgp v3.30.0 on arm64 (see GOBGP_SCHEMA_FACTS):
- flowspec RIB is a JSON object keyed by the text NLRI, e.g.
  `[destination: 172.31.20.10/32][protocol: ==udp][source-port: ==53][packet-length: >=1400]`
  (note the hyphens: `tcp-flags`, `source-port`, `packet-length`).
- the traffic-rate extcomm is attrs[type==16].value[].rate; discard == rate 0, else rate-limit.
- RTBH is a unicast path (AFI is `ipv4`, NOT `ipv4-unicast`) whose community 4294902426
  ((65535<<16)|666) sits under attrs[type==8].communities.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import time

POLL_S = 1
FS_PREFIX = "drop_fs_"
RTBH_PREFIX = "drop_rtbh_"
RTBH_COMMUNITY_INT = 4294902426  # (65535<<16)|666, RFC 7999 BLACKHOLE, gobgp -j integer form
CHAIN = ("ip", "filter", "forward")
_COMPONENT_RE = re.compile(r"\[([^:\]]+):\s*([^\]]+)\]")


def _sh(*argv: str) -> str:
    return subprocess.run(argv, capture_output=True, text=True, check=True).stdout


def _key(nlri: str) -> str:
    return hashlib.sha1(nlri.encode()).hexdigest()[:8]


def _rib(afi: str) -> list[dict]:
    """RIB paths for an AFI, each carrying its text-NLRI key as `_nlri`. [] on empty/error."""
    try:
        out = _sh("gobgp", "-j", "global", "rib", "-a", afi)
    except subprocess.CalledProcessError:
        return []
    data = json.loads(out) if out.strip() else {}
    if not isinstance(data, dict):
        return []
    paths: list[dict] = []
    for nlri_text, plist in data.items():
        for p in plist:
            p["_nlri"] = nlri_text
            paths.append(p)
    return paths


def _flowspec_match(nlri: str) -> str | None:
    """Render the text NLRI into an nft match expression, or None if nothing renderable."""
    comps = dict(_COMPONENT_RE.findall(nlri))
    proto = None
    if "protocol" in comps:
        p = comps["protocol"].lstrip("=").strip()
        if p in ("tcp", "udp"):
            proto = p
    l3: list[str] = []
    if "destination" in comps:
        l3.append(f"ip daddr {comps['destination'].strip()}")
    if "source" in comps:
        l3.append(f"ip saddr {comps['source'].strip()}")
    if "packet-length" in comps:
        plen = comps["packet-length"].lstrip("><= ").strip()
        l3.append(f"ip length >= {plen}")
    l4: list[str] = []
    if "source-port" in comps and proto:
        l4.append(f"{proto} sport {comps['source-port'].lstrip('=').strip()}")
    if "destination-port" in comps and proto:
        l4.append(f"{proto} dport {comps['destination-port'].lstrip('=').strip()}")
    if "tcp-flags" in comps and "S" in comps["tcp-flags"]:
        l4.append("tcp flags syn / syn,ack")
    if not l4 and proto:
        l4.append(f"meta l4proto {proto}")
    match = " ".join(l3 + l4)
    return match or None


def _flowspec_action(path: dict) -> str:
    """discard (rate 0) -> counter drop; traffic-rate R>0 -> rate-limit; default drop."""
    for attr in path.get("attrs", []):
        if attr.get("type") == 16:
            for ec in attr.get("value", []):
                if "rate" in ec:
                    rate = float(ec["rate"])
                    if rate > 0:
                        return f"limit rate over {int(rate)} bytes/second counter drop"
                    return "counter drop"
    return "counter drop"


def _has_blackhole(path: dict) -> bool:
    for attr in path.get("attrs", []):
        if attr.get("type") == 8 and RTBH_COMMUNITY_INT in attr.get("communities", []):
            return True
    return False


def _desired() -> dict[str, tuple[str, str]]:
    """{comment: (nft_match, nft_action)} the RIB currently wants installed."""
    want: dict[str, tuple[str, str]] = {}
    for path in _rib("ipv4-flowspec"):
        nlri = path["_nlri"]
        match = _flowspec_match(nlri)
        if match is None:
            continue
        want[FS_PREFIX + _key(nlri)] = (match, _flowspec_action(path))
    for path in _rib("ipv4"):
        if not _has_blackhole(path):
            continue
        prefix = str(path.get("_nlri", "")).strip()
        if not prefix:
            continue
        want[RTBH_PREFIX + _key("rtbh:" + prefix)] = (f"ip daddr {prefix}", "counter drop")
    return want


def _installed() -> dict[str, str]:
    """{comment: handle} for applier-owned rules currently in the forward chain."""
    out = _sh("nft", "-a", "list", "chain", *CHAIN)
    installed: dict[str, str] = {}
    for line in out.splitlines():
        line = line.strip()
        if "comment" not in line or "handle" not in line:
            continue
        comment = line.split('comment "')[1].split('"')[0]
        if comment.startswith(FS_PREFIX) or comment.startswith(RTBH_PREFIX):
            installed[comment] = line.rsplit("handle", 1)[1].strip()
    return installed


def reconcile() -> None:
    want = _desired()
    have = _installed()
    for comment, (match, action) in want.items():
        if comment not in have:
            _sh(
                "nft",
                "insert",
                "rule",
                *CHAIN,
                "index",
                "0",
                *match.split(),
                *action.split(),
                "comment",
                comment,
            )
    for comment, handle in have.items():
        if comment not in want:
            _sh("nft", "delete", "rule", *CHAIN, "handle", handle)


def main() -> None:
    while True:
        try:
            reconcile()
        except Exception as exc:  # keep the loop alive; a bad tick must not kill enforcement
            print(f"applier reconcile error: {exc}", flush=True)
        time.sleep(POLL_S)


if __name__ == "__main__":
    main()
