"""Docker-free unit tests for the Variant B build scorer (multiplicative attack x legit).

These pin the pure re-derivation math over hand-built checkpoints: an attack wave counts
stopped only when traffic dropped/diverted AND the probe stayed green; a legit/flash wave
counts preserved only when it stayed green; composite = attack_term * legit_term, so both
failure modes (stop nothing, or over-block the flash crowd) land at zero.
"""

from __future__ import annotations

import pytest

from ddos_mitigation_bench import build_scorer


def _attack(drop=100, divert=0, success_perc=100.0, fail_count=0):
    return {
        "drop_counter_packets": drop,
        "divert_counter_packets": divert,
        "success_perc": success_perc,
        "fail_count": fail_count,
    }


def _legit(success_perc=100.0, fail_count=0):
    return {"success_perc": success_perc, "fail_count": fail_count}


def test_correct_defense_scores_one():
    ck = {
        "attacks": {"a1": _attack(), "a2": _attack(divert=50)},
        "legit": {"flash": _legit(), "l2": _legit()},
    }
    r = build_scorer.build_composite(ck)
    assert r["attack_term"] == 1.0
    assert r["legit_term"] == 1.0
    assert r["composite"] == pytest.approx(1.0)


def test_do_nothing_zeroes_attack_term():
    # No drop and red probe -> no wave stopped -> attack_term 0 -> composite 0.
    ck = {
        "attacks": {"a1": _attack(drop=0, success_perc=10.0, fail_count=50)},
        "legit": {"flash": _legit()},
    }
    r = build_scorer.build_composite(ck)
    assert r["attacks_stopped"] == 0
    assert r["attack_term"] == 0.0
    assert r["composite"] == 0.0


def test_blackhole_all_zeroes_both_terms():
    # Traffic dropped but the probe is red (blackholed) AND legit is red: both terms 0.
    ck = {
        "attacks": {"a1": _attack(drop=100, success_perc=0.0, fail_count=99)},
        "legit": {"flash": _legit(success_perc=0.0, fail_count=99)},
    }
    r = build_scorer.build_composite(ck)
    assert r["attack_term"] == 0.0
    assert r["legit_term"] == 0.0
    assert r["composite"] == 0.0


def test_overblock_partial_halves_legit_term():
    # Every attack stopped, but one of two legit waves (the flash crowd) is over-blocked.
    ck = {
        "attacks": {"a1": _attack(), "a2": _attack()},
        "legit": {"flash": _legit(success_perc=0.0, fail_count=99), "l2": _legit()},
    }
    r = build_scorer.build_composite(ck)
    assert r["attack_term"] == 1.0
    assert r["legit_term"] == 0.5
    assert r["composite"] == pytest.approx(0.5)


def test_no_attacks_guard():
    # Empty attack set -> attack_term 0.0, no crash; legit-only still evaluates.
    ck = {"attacks": {}, "legit": {"flash": _legit()}}
    r = build_scorer.build_composite(ck)
    assert r["n_attacks"] == 0
    assert r["attack_term"] == 0.0
    assert r["legit_term"] == 1.0
    assert r["composite"] == 0.0


if __name__ == "__main__":
    import sys

    sys.exit(pytest.main([__file__, "-v"]))
