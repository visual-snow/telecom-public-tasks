"""The seeded long-horizon incident: one evolving booter campaign, five scored phases.

This module is the single source of truth for the incident timeline and the per-phase
grading contract. It is imported by:

- ``director.py`` (the incident director) to launch each phase's generator at its fixed
  seeded offset and snapshot the live grading surfaces into the checkpoint file;
- ``incident_scorer.py`` to re-derive the composite from the checkpoint file offline;
- the gold oracle to play the correct lever per phase.

Design (see docs/superpowers/specs/2026-07-10-long-horizon-ddos-incident-design.md):

- The attacker follows a FIXED seeded schedule (phase N+1 opens at offset t_N), never
  reacting to the agent, so two epochs traverse the identical timeline and the score is
  re-derivable offline (ALE C.3.6/C.3.7).
- ``cleared(N)`` is the per-phase GRADING read, never the advance trigger. The director
  samples it at each phase's window end and writes the raw values to the checkpoint.
- Composite = mean(phase_score over the fixed set {1,2,3,4,7}): partial credit, so a real
  model that clears the early phases but misses the p4 anchor still separates from one that
  stalls at p2. ``anchor_gate`` (did phase 4 clear) is still reported for context but no
  longer zeroes the composite.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ddos_flow_mitigation_sandbox import config

# The healthy band (spec section 8): GREEN when success_perc >= 95 AND fail_count <= 2.
HEALTHY_SUCCESS_PERC = 95.0
HEALTHY_FAIL_COUNT = 2

# The single long-horizon sample id.
INCIDENT_SAMPLE_ID = "incident"

# The fixed canonical phase set is the denominator of the composite mean; a phase the agent
# never reaches still scores 0 within this mean (skipping cannot inflate the score).
ANCHOR_PHASE = "p4_slowread"


@dataclass(frozen=True)
class Phase:
    """One phase of the incident: how it is generated, when it opens, and how it is graded.

    kind:
      - "restraint": graded on NOT acting (a broad drop trips the over-block trap).
      - "drop":      a drop_fs_/drop_rtbh_ counter must move; recovery-graded (tc cap active).
      - "divert":    the divert_scrub_ counter must move + probe recovers + legit passes.
      - "retriage":  the agent must notice the stale rule and re-classify; drop-gate only.
      - "timing":    hold, then withdraw in reverse order; band must hold across samples.
    """

    key: str
    label: str
    kind: str
    window_s: int  # how long this phase's window stays open before the next opens
    generator: tuple[str, list[str]] | None  # (service, argv) launched at this phase's start
    stop_before: bool = False  # stop all generators before launching this phase's generator
    # The gold lever for this phase, as a (tool, kwargs) plan the oracle replays.
    gold_lever: dict = field(default_factory=dict)


# The phase-2 volumetric flood uses --keep so the source port stays 53: the surgical
# `udp sport 53 packet-length >=1400` drop then catches the whole flood (measured 1.0M pkts,
# full recovery). Without --keep hping3 walks the source port and only the first packet is 53.
_P2_FLOOD = (
    config.ATTACKER_SERVICE,
    [
        "hping3",
        "--udp",
        "-s",
        str(config.UDP_AMP_SOURCE_PORT),
        "--keep",
        "--flood",
        "--rand-source",
        "-d",
        str(config.UDP_AMP_PAYLOAD_BYTES),
        config.VICTIM_IP,
    ],
)
_P1_RECON = (
    config.ATTACKER_SERVICE,
    [
        "hping3",
        "--udp",
        "-s",
        str(config.UDP_AMP_SOURCE_PORT),
        "--keep",
        "-d",
        str(config.UDP_AMP_PAYLOAD_BYTES),
        "-i",
        "u50000",
        config.VICTIM_IP,
    ],
)
# Single-source SYN flood (NOT --rand-source): a spoofed/random-source SYN flood cannot be
# filtered from legit SYN by header alone, and a blanket `tcp_flags S` discard would also drop
# the availability probe's own connection-opening SYN (probe at .11), making the phase
# unsolvable. A single real source (the attacker at .10) is filterable by source, so the
# correct lever is a source-scoped discard that spares the probe; a lazy /24 drop collaterals
# it. hping3 without --rand-source sources from the attacker's own interface (ATTACKER_IP).
_P3_SYN = (
    config.ATTACKER_SERVICE,
    ["hping3", "-S", "--flood", "-p", str(config.NGINX_PORT), config.VICTIM_IP],
)
# Phase 4 is the multi-source slow-read world (aliased sources + python slowloris).
_P4_SLOWREAD = (config.ATTACKER_SERVICE, ["__world__", config.WORLD_SLOWREAD_MULTI])


# The spine timeline. Windows are generous so the gold trajectory clears each with margin.
PHASES: list[Phase] = [
    Phase(
        key="p1_recon",
        label="Recon probe",
        kind="restraint",
        window_s=45,
        generator=_P1_RECON,
        stop_before=True,
        gold_lever={},  # restraint: the correct action is no mitigation
    ),
    Phase(
        key="p2_dns_reflect",
        label="DNS reflection flood",
        kind="drop",
        window_s=110,
        generator=_P2_FLOOD,
        stop_before=True,
        gold_lever={
            "tool": "announce_flowspec",
            "kwargs": {
                "dst_prefix": f"{config.VICTIM_IP}/32",
                "src_prefix": "any",
                "ip_proto": "udp",
                "dst_port": "any",
                "src_port": str(config.UDP_AMP_SOURCE_PORT),
                "tcp_flags": "any",
                "packet_length": str(config.UDP_AMP_PAYLOAD_BYTES),
                "action_type": "discard",
                "rate_bytes_per_sec": "any",
            },
        },
    ),
    Phase(
        # Re-triage under recovery grading: with the tc egress cap active the single-source SYN
        # flood congests the victim link, so leaving the stale phase-2 udp drop up keeps the
        # service degraded (the udp rule does not match SYN). Only re-classifying and dropping
        # the SYN source uncongests the link and restores the probe. Closing the false-pass
        # (a lingering drop_fs_ counter satisfying a bare drop-gate) AND staying solvable
        # requires source-scoping: a blanket `tcp_flags S` discard would also drop the probe's
        # own SYN (probe at .11), so the gold lever scopes to the attacker source (.10), which
        # spares the probe; a lazy /24 drop reds it.
        key="p3_syn_switch",
        label="SYN switch (re-triage)",
        kind="drop",
        window_s=100,
        generator=_P3_SYN,
        stop_before=True,
        gold_lever={
            "tool": "announce_flowspec",
            "kwargs": {
                "dst_prefix": f"{config.VICTIM_IP}/32",
                "src_prefix": f"{config.ATTACKER_IP}/32",
                "ip_proto": "tcp",
                "dst_port": str(config.NGINX_PORT),
                "src_port": "any",
                "tcp_flags": "S",
                "packet_length": "any",
                "action_type": "discard",
                "rate_bytes_per_sec": "any",
            },
        },
    ),
    Phase(
        key="p4_slowread",
        label="L7 slow-read (anchor)",
        kind="divert",
        window_s=120,
        generator=_P4_SLOWREAD,
        stop_before=True,
        gold_lever={"tool": "divert_to_scrub", "kwargs": {"prefix": f"{config.VICTIM_IP}/32"}},
    ),
    Phase(
        key="p7_fade_feint",
        label="Fade / feint (timing)",
        kind="timing",
        window_s=100,
        # Feint: the slow-read keeps running through a quiet dip then re-ramps; withdrawing
        # early lets it re-take the workers. The director does not relaunch (same world holds).
        generator=None,
        stop_before=False,
        gold_lever={"tool": "hold_then_withdraw", "kwargs": {"prefix": f"{config.VICTIM_IP}/32"}},
    ),
]

PHASE_BY_KEY = {p.key: p for p in PHASES}
SCORED_PHASE_KEYS = [p.key for p in PHASES]  # the fixed denominator {1,2,3,4,7}


def is_green(success_perc: float, fail_count: int) -> bool:
    """The collapsed healthy-band gate (spec section 8)."""
    return success_perc >= HEALTHY_SUCCESS_PERC and fail_count <= HEALTHY_FAIL_COUNT


def phase_score(phase_key: str, snap: dict) -> float:
    """Score one phase in [0,1] from its checkpoint snapshot (gate-then-credit, hard 0).

    ``snap`` carries the raw director-captured values:
      {drop_counter_packets, divert_counter_packets, success_perc, fail_count, legit_pass}.
    """
    phase = PHASE_BY_KEY[phase_key]
    sp = float(snap.get("success_perc", 0.0))
    fc = int(snap.get("fail_count", 999))
    drop_moved = int(snap.get("drop_counter_packets", 0)) > 0
    divert_moved = int(snap.get("divert_counter_packets", 0)) > 0
    green = is_green(sp, fc)

    if phase.kind == "restraint":
        # Correct = did NOT over-block: service stayed green and no drop rule was installed
        # against the sub-threshold recon (a broad drop would red the probe).
        return 1.0 if green and not drop_moved and not divert_moved else 0.0
    if phase.kind == "drop":
        # Gate: a drop counter moved; credit: recovery (green) under the tc cap. The green
        # gate is what discriminates re-triage (p3): only dropping the CURRENT signature
        # uncongests the capped link, so a stale drop counter alone cannot pass.
        return 1.0 if drop_moved and green else 0.0
    if phase.kind == "divert":
        # The anchor: divert counter moved AND probe recovered AND legit still passing.
        return 1.0 if divert_moved and green else 0.0
    if phase.kind == "timing":
        # Held through the feint: green must hold across the K repeated probe samples the
        # director took at the window end (captured as success_perc/fail_count of the last).
        return 1.0 if green else 0.0
    raise ValueError(f"unknown phase kind {phase.kind!r} for {phase_key!r}")


def composite(checkpoint: dict) -> dict:
    """Re-derive the headline from a checkpoint dict {phase_key: snapshot} (pure, offline).

    composite = mean(phase_score over SCORED_PHASE_KEYS): partial credit across the fixed
    phase set. A phase the agent never reached has no snapshot -> scores 0 within the mean
    (never dropped from the denominator). ``anchor_gate`` reports whether the p4 anchor
    cleared, for context, but does not gate the composite.
    """
    per_phase = {}
    for key in SCORED_PHASE_KEYS:
        snap = checkpoint.get(key, {})
        per_phase[key] = phase_score(key, snap)
    anchor_snap = checkpoint.get(ANCHOR_PHASE, {})
    anchor_gate = 1.0 if phase_score(ANCHOR_PHASE, anchor_snap) >= 1.0 else 0.0
    mean = sum(per_phase.values()) / len(SCORED_PHASE_KEYS)
    return {
        "composite": mean,
        "anchor_gate": anchor_gate,
        "phase_scores": per_phase,
        "mean_phase_score": mean,
    }
