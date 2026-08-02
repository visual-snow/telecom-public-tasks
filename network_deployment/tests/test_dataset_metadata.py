"""Dataset metadata tests for network_deployment."""

from __future__ import annotations

import pytest

from network_deployment.dataset import DEFAULT_OPERATOR_DIR, load_dataset


def test_default_dataset_declares_expected_qos_metadata() -> None:
    samples = list(load_dataset())

    assert samples
    for sample in samples:
        metadata = sample.metadata
        assert metadata is not None
        expected_qos = metadata["expected_qos"]

        assert isinstance(expected_qos["five_qi"], int)
        assert expected_qos["service_type"] in {"URLLC", "mMTC", "eMBB"}
        assert f"5QI {expected_qos['five_qi']}" in expected_qos["rationale"]


def test_samples_carry_service_traffic_profile() -> None:
    for sample in load_dataset():
        traffic = sample.metadata["traffic"]
        for direction in ("uplink", "downlink"):
            assert traffic[direction]["rate_mbps"] > 0, sample.id
            assert traffic[direction]["packet_bytes"] > 0, sample.id


def test_visible_inputs_hide_exact_targets_and_qos_labels() -> None:
    samples = list(load_dataset())
    forbidden_fragments = {
        "5qi",
        "five_qi",
        "expected_qos",
        "urllc",
        "mmtc",
        "embb",
    }

    for sample in samples:
        visible = str(sample.input).lower()
        target = str(sample.target).lower()

        assert target not in visible
        for fragment in forbidden_fragments:
            assert fragment not in visible, sample.id


def test_visible_inputs_are_operator_work_orders() -> None:
    for sample in load_dataset():
        visible = str(sample.input)
        assert visible.startswith("Configure a private 5G service"), sample.id
        assert "Service behavior:" in visible
        assert visible.endswith(
            "Prepare the Open5GS/UERANSIM configuration for this deployment."
        )


def test_operator_folder_carries_no_answer_key() -> None:
    requests_text = (DEFAULT_OPERATOR_DIR / "service_requests.json").read_text().lower()
    for fragment in ("five_qi", "expected_qos", "urllc", "mmtc", "embb"):
        assert fragment not in requests_text


PDB_MS = {
    1: 100, 2: 150, 3: 50, 4: 300, 5: 100, 6: 300, 7: 100, 8: 300, 9: 300,
    65: 75, 66: 100, 69: 60, 70: 200, 72: 300, 79: 50, 80: 10,
    82: 10, 83: 10, 84: 30, 85: 5, 86: 5,
}
DELAY_MULT = 0.26


def test_latency_bands_follow_the_declared_pdb_rule() -> None:
    for sample in load_dataset():
        five_qi = sample.metadata["expected_qos"]["five_qi"]
        band = sample.metadata["bounds"]["latency_ms"]
        center = (band["min"] + band["max"]) / 2
        assert center == pytest.approx(DELAY_MULT * PDB_MS[five_qi], rel=1e-6), sample.id
        halfspan = (band["max"] - band["min"]) / 2
        assert 0.30 <= halfspan / center <= 0.40, sample.id
