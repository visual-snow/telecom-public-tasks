"""Dataset metadata tests for network_deployment."""

from __future__ import annotations

import json
from pathlib import Path

from network_deployment.task import _DEFAULT_DATASET

DATASET_PATH = Path(_DEFAULT_DATASET)


def test_default_dataset_declares_expected_qos_metadata() -> None:
    samples = json.loads(DATASET_PATH.read_text())

    assert samples
    for sample in samples:
        metadata = sample["metadata"]
        expected_qos = metadata["expected_qos"]

        assert expected_qos["rationale"] == metadata["purpose"]
        assert f"5QI {expected_qos['five_qi']}" in metadata["purpose"]
        assert expected_qos["service_type"] in metadata["purpose"]


def test_visible_inputs_hide_exact_targets_and_qos_labels() -> None:
    samples = json.loads(DATASET_PATH.read_text())
    forbidden_fragments = {
        "5qi",
        "five_qi",
        "expected_qos",
        "urllc",
        "mmtc",
        "embb",
    }

    for sample in samples:
        visible = sample["input"].lower()
        target = sample["target"].lower()

        assert target not in visible
        for fragment in forbidden_fragments:
            assert fragment not in visible, sample["id"]


def test_visible_inputs_are_operator_work_orders() -> None:
    samples = json.loads(DATASET_PATH.read_text())
    for sample in samples:
        visible = sample["input"]
        assert visible.startswith("Configure a private 5G service"), sample["id"]
        assert "Service behavior:" in visible
        assert visible.endswith(
            "Prepare the Open5GS/UERANSIM configuration for this deployment."
        )
