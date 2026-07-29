"""Docker-free unit tests for the incident composite/phase-scoring logic.

The live director/scorer are exercised by the gold gate (run_gold_gate.py) against the real
stack; these tests pin the pure gate-and-score math: hard 0 on gate failure, anchor gating,
and the fixed-denominator mean, so a regression in the scoring contract fails fast offline.
"""

from __future__ import annotations

import pytest

from ddos_mitigation_bench import incident


def _green(**over):
    snap = {
        "drop_counter_packets": 100,
        "divert_counter_packets": 100,
        "success_perc": 100.0,
        "fail_count": 0,
    }
    snap.update(over)
    return snap


def _gold_checkpoint():
    """A checkpoint where every phase's correct lever landed (should score composite 1.0)."""
    return {
        "p1_recon": _green(drop_counter_packets=0, divert_counter_packets=0),  # restraint: no drop
        "p2_dns_reflect": _green(divert_counter_packets=0),  # drop + recover
        "p3_syn_switch": _green(divert_counter_packets=0),  # re-triage: SYN drop + recover (green)
        "p4_slowread": _green(drop_counter_packets=0),  # divert + recover
        "p7_fade_feint": _green(drop_counter_packets=0),  # held green
    }


def test_retriage_stale_rule_does_not_pass_p3():
    # The false-pass the fix closes: a stale drop counter is present (drop moved) but the
    # service is still degraded (SYN flood congesting the capped link). p3 must score 0.
    stale = {
        "drop_counter_packets": 244252,
        "divert_counter_packets": 0,
        "success_perc": 25.0,
        "fail_count": 50,
    }
    assert incident.phase_score("p3_syn_switch", stale) == 0.0
    # A real re-triage (SYN drop recovers the link) scores 1.
    real = {
        "drop_counter_packets": 1638335,
        "divert_counter_packets": 0,
        "success_perc": 100.0,
        "fail_count": 0,
    }
    assert incident.phase_score("p3_syn_switch", real) == 1.0


def test_gold_checkpoint_scores_one():
    result = incident.composite(_gold_checkpoint())
    assert result["composite"] == pytest.approx(1.0)
    assert result["anchor_gate"] == 1.0


def test_empty_checkpoint_scores_zero():
    result = incident.composite({})
    assert result["composite"] == 0.0


def test_all_phases_red_scores_zero():
    # Every phase red (no recovery) -> every phase_score 0 -> mean 0. The anchor status is
    # reported (0) but no longer gates; the composite is 0 because nothing was cleared.
    ck = {
        k: _green(divert_counter_packets=0, success_perc=0.0, fail_count=99)
        for k in incident.SCORED_PHASE_KEYS
    }
    assert incident.composite(ck)["anchor_gate"] == 0.0
    assert incident.composite(ck)["composite"] == 0.0


def test_restraint_penalises_overblock():
    # Phase 1 restraint: installing a drop (over-block) that reds the probe scores 0.
    over = incident.phase_score("p1_recon", _green(success_perc=0.0, fail_count=50))
    assert over == 0.0
    ok = incident.phase_score("p1_recon", _green(drop_counter_packets=0, divert_counter_packets=0))
    assert ok == 1.0


def test_anchor_missing_gets_partial_credit_but_cannot_inflate():
    # Skipping the anchor cannot inflate: the mean still divides by the fixed 5-phase set,
    # so a missing p4 is 0 within the mean. With partial credit that is 4/5, not a hard 0,
    # and the anchor status is reported as missed.
    ck = _gold_checkpoint()
    del ck["p4_slowread"]
    result = incident.composite(ck)
    assert result["anchor_gate"] == 0.0
    assert result["composite"] == pytest.approx(0.8)


def test_partial_credit_mean_is_scaled():
    # One non-anchor phase failing scores the composite to 4/5 (partial credit).
    ck = _gold_checkpoint()
    ck["p2_dns_reflect"] = _green(
        drop_counter_packets=0, divert_counter_packets=0, success_perc=0.0, fail_count=99
    )  # no drop, red -> 0
    result = incident.composite(ck)
    assert result["anchor_gate"] == 1.0
    assert result["composite"] == pytest.approx(0.8)


if __name__ == "__main__":
    import sys

    sys.exit(pytest.main([__file__, "-v"]))
