"""The long-horizon incident scorer: a pure offline re-derivation from the checkpoint.

The director (director.py) is the sole live grader; it snapshots each phase's raw grading
surfaces (drop/divert counters + availability probe) into the checkpoint at the phase's
window end. This scorer reads ONLY that checkpoint (no live read at grade time) and computes:

    composite = mean(phase_score over the fixed set {1,2,3,4,7})

so the score is re-derivable offline against a saved trajectory (ALE C.3.6). A phase the
agent never reached has no snapshot and scores 0 within the mean (partial credit). The
p4-anchor status is reported (anchor_gate) but no longer zeroes the composite. No output /
a crashed agent is composite 0.
"""

from __future__ import annotations

from inspect_ai.scorer import Score, Scorer, Target, mean, scorer, stderr
from inspect_ai.solver import TaskState

from ddos_mitigation_bench import incident
from ddos_mitigation_bench.director import CHECKPOINT_KEY


def _checkpoint(state: TaskState) -> dict:
    """The per-phase checkpoint the director wrote (store first, then metadata fallback)."""
    ckpt = state.store.get(CHECKPOINT_KEY)
    if not ckpt:
        ckpt = state.metadata.get(CHECKPOINT_KEY)
    return ckpt or {}


@scorer(metrics=[mean(), stderr()])
def incident_score() -> Scorer:
    """Grade the composed incident from the offline checkpoint (composite in [0,1])."""

    async def score(state: TaskState, target: Target) -> Score:
        checkpoint = _checkpoint(state)
        result = incident.composite(checkpoint)
        phase_lines = ", ".join(
            f"{k}={result['phase_scores'][k]:.0f}" for k in incident.SCORED_PHASE_KEYS
        )
        explanation = (
            f"composite={result['composite']:.3f} = mean(phase_scores) "
            f"(p4 anchor {'cleared' if result['anchor_gate'] else 'missed'}); "
            f"phases: {phase_lines}"
        )
        return Score(
            value=result["composite"],
            answer=f"composite={result['composite']:.3f}",
            explanation=explanation,
            metadata={
                "phase_scores": result["phase_scores"],
                "anchor_gate": result["anchor_gate"],
                "mean_phase_score": result["mean_phase_score"],
                "checkpoint": checkpoint,
                "grading_mode": state.metadata.get("grading_mode", "recovery-graded"),
            },
        )

    return score
