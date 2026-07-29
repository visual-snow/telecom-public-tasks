"""Docker-free unit tests for the Variant B held-out attack set generator.

These pin the generator contract the grade-director relies on: deterministic per seed,
varied across seeds, multi-vector, and never identical to the sample the agent tuned on.
"""

from __future__ import annotations

from ddos_flow_mitigation_sandbox import config

from ddos_mitigation_bench.heldout import SAMPLE_WAVE, Wave, heldout_waves


def test_count_is_four():
    assert len(heldout_waves(7)) == 4


def test_deterministic_same_seed():
    assert heldout_waves(7) == heldout_waves(7)


def test_seed_varies_output():
    assert heldout_waves(7) != heldout_waves(8)
    # The variation is in the attack params (source ports / payloads), not just keys.
    argvs7 = [w.argv for w in heldout_waves(7)]
    argvs8 = [w.argv for w in heldout_waves(8)]
    assert argvs7 != argvs8


def test_covers_multiple_vector_classes():
    classes = {w.vector_class for w in heldout_waves(7)}
    assert len(classes) >= 2


def test_includes_class_not_in_sample():
    assert any(w.vector_class != SAMPLE_WAVE.vector_class for w in heldout_waves(7))


def test_no_wave_matches_sample_argv():
    assert all(w.argv != SAMPLE_WAVE.argv for w in heldout_waves(7))


def test_every_wave_is_hping3_against_victim():
    for w in heldout_waves(7):
        assert w.argv[0] == "hping3"
        assert config.VICTIM_IP in w.argv
        assert w.service == config.ATTACKER_SERVICE
        assert isinstance(w, Wave)


def test_keys_unique():
    waves = heldout_waves(7)
    assert len({w.key for w in waves}) == len(waves)


if __name__ == "__main__":
    import sys

    import pytest

    sys.exit(pytest.main([__file__, "-v"]))
