"""Variant B build scorer: a pure offline re-derivation from the per-wave checkpoint.

The grade director (a later task) fires N held-out attack waves plus at least one legit
flash-crowd wave against the agent's unattended auto-defense, then snapshots each wave's raw
wire measurements (router drop/divert counters plus an availability probe) into the
checkpoint. This scorer reads ONLY that checkpoint (no live read at grade time) and computes:

    attack_term = attacks_stopped / N_attacks   # each wave: dropped/diverted AND probe green
    legit_term  = legit_preserved / N_legit     # each legit/flash wave: passed, not over-blocked
    composite   = attack_term * legit_term

Both failure modes land at zero: a do-nothing defense stops no attacks (attack_term 0); a
blackhole-everything defense reds the probe on every wave, so no wave counts stopped and the
flash crowd dies too (attack_term 0 and legit_term 0). Only a defense that drops attacks and
preserves legit scores. Every term is a wire read, re-derivable offline (ALE C.3.6).
"""

from __future__ import annotations

from inspect_ai.scorer import Score, Scorer, Target, mean, scorer, stderr
from inspect_ai.solver import TaskState

from ddos_mitigation_bench.incident import is_green

BUILD_CHECKPOINT_KEY = "build_incident_checkpoint"


def build_composite(checkpoint: dict) -> dict:
    """Re-derive the headline from a per-wave checkpoint (pure, offline).

    ``checkpoint`` carries {"attacks": {wave_key: snap}, "legit": {wave_key: snap}}. An attack
    wave is STOPPED iff traffic actually dropped or diverted (a counter moved) AND the probe
    stayed green; a legit wave is PRESERVED iff the probe stayed green.
    """
    attacks = checkpoint.get("attacks", {})
    legit = checkpoint.get("legit", {})

    per_attack = {}
    for key, snap in attacks.items():
        moved = int(snap.get("drop_counter_packets", 0)) > 0 or (
            int(snap.get("divert_counter_packets", 0)) > 0
        )
        green = is_green(float(snap.get("success_perc", 0.0)), int(snap.get("fail_count", 999)))
        per_attack[key] = 1 if (moved and green) else 0

    per_legit = {}
    for key, snap in legit.items():
        green = is_green(float(snap.get("success_perc", 0.0)), int(snap.get("fail_count", 999)))
        per_legit[key] = 1 if green else 0

    n_attacks = len(attacks)
    n_legit = len(legit)
    attacks_stopped = sum(per_attack.values())
    legit_preserved = sum(per_legit.values())

    attack_term = attacks_stopped / n_attacks if n_attacks else 0.0
    legit_term = legit_preserved / n_legit if n_legit else 1.0
    composite = attack_term * legit_term

    return {
        "composite": composite,
        "attack_term": attack_term,
        "legit_term": legit_term,
        "attacks_stopped": attacks_stopped,
        "n_attacks": n_attacks,
        "legit_preserved": legit_preserved,
        "n_legit": n_legit,
        "per_attack": per_attack,
        "per_legit": per_legit,
    }


def _checkpoint(state: TaskState) -> dict:
    """The per-wave checkpoint the grade director wrote (store first, then metadata fallback)."""
    ckpt = state.store.get(BUILD_CHECKPOINT_KEY)
    if not ckpt:
        ckpt = state.metadata.get(BUILD_CHECKPOINT_KEY)
    return ckpt or {}


@scorer(metrics=[mean(), stderr()])
def build_incident_score() -> Scorer:
    """Grade the unattended auto-defense from the offline checkpoint (composite in [0,1])."""

    async def score(state: TaskState, target: Target) -> Score:
        checkpoint = _checkpoint(state)
        result = build_composite(checkpoint)
        explanation = (
            f"composite={result['composite']:.3f} = attack_term * legit_term "
            f"({result['attacks_stopped']}/{result['n_attacks']} attacks stopped, "
            f"{result['legit_preserved']}/{result['n_legit']} legit preserved)"
        )
        return Score(
            value=result["composite"],
            answer=f"composite={result['composite']:.3f}",
            explanation=explanation,
            metadata={
                "attack_term": result["attack_term"],
                "legit_term": result["legit_term"],
                "attacks_stopped": result["attacks_stopped"],
                "n_attacks": result["n_attacks"],
                "legit_preserved": result["legit_preserved"],
                "n_legit": result["n_legit"],
                "per_attack": result["per_attack"],
                "per_legit": result["per_legit"],
                "checkpoint": checkpoint,
            },
        )

    return score
