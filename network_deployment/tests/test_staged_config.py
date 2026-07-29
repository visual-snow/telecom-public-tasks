"""Tests for staged network-deployment config diagnostics."""

from __future__ import annotations

from inspect_ai.solver import TaskState

from network_deployment.sandbox.state import EndToEndSubmission
from network_deployment.tools.staged_config import (
    COMPONENT_NAMES,
    DISPLAY_NAMES,
    consistency_warnings,
    missing_components,
    structural_validation_errors,
)


def _submission() -> EndToEndSubmission:
    state = TaskState(
        model="test/mock",
        sample_id="sample",
        epoch=1,
        input="configure the network",
        messages=[],
        metadata={},
    )
    return state.store_as(EndToEndSubmission)


def _set_complete_configs(submission: EndToEndSubmission) -> None:
    submission.nrf_config = {"plmn_mcc": "999", "plmn_mnc": "70", "sbi_port": 7777}
    submission.amf_config = {
        "plmn_mcc": "999",
        "plmn_mnc": "70",
        "tac": 1,
        "supported_snssai": [{"sst": 1, "sd": "000001"}],
        "integrity_order": ["NIA2", "NIA1", "NIA0"],
        "ciphering_order": ["NEA0", "NEA1", "NEA2"],
    }
    submission.smf_config = {
        "dnn": "internet",
        "subnet": "10.45.0.0/16",
        "snssai": [{"sst": 1, "sd": "000001"}],
    }
    submission.upf_config = {"dnn": "internet", "subnet": "10.45.0.0/16"}
    submission.gnb_config = {
        "plmn_mcc": "999",
        "plmn_mnc": "70",
        "tac": 1,
        "snssai": [{"sst": 1, "sd": "000001"}],
    }
    submission.ue_config = {
        "imsi": "999700000000001",
        "key": "465B5CE8B199B49FAA5F0A2EE238A6BC",
        "opc": "E8ED289DEBA952E4283B54E88E6183CA",
        "plmn_mcc": "999",
        "plmn_mnc": "70",
        "snssai": [{"sst": 1, "sd": "000001"}],
        "dnn": "internet",
    }
    submission.subscriber_config = {
        "imsi": "999700000000001",
        "key": "465B5CE8B199B49FAA5F0A2EE238A6BC",
        "opc": "E8ED289DEBA952E4283B54E88E6183CA",
        "five_qi": 9,
        "arp_priority": 9,
        "ambr_ul_mbps": 1.0,
        "ambr_dl_mbps": 1.0,
        "sst": 1,
        "sd": "000001",
        "dnn": "internet",
    }


def test_missing_components_lists_absent_configs() -> None:
    sub = _submission()
    assert missing_components(sub) == [
        DISPLAY_NAMES[name] for name in COMPONENT_NAMES
    ]


def test_structural_validation_reports_missing_component() -> None:
    sub = _submission()
    _set_complete_configs(sub)
    sub.gnb_config = None

    assert structural_validation_errors(sub) == ["Missing gNB config"]


def test_consistency_warnings_report_configured_mismatches_only() -> None:
    sub = _submission()
    sub.smf_config = {
        "dnn": "internet",
        "subnet": "10.45.0.0/16",
        "snssai": [{"sst": 1, "sd": "000001"}],
    }
    sub.ue_config = {
        "imsi": "999700000000001",
        "key": "465B5CE8B199B49FAA5F0A2EE238A6BC",
        "opc": "E8ED289DEBA952E4283B54E88E6183CA",
        "plmn_mcc": "999",
        "plmn_mnc": "70",
        "snssai": [{"sst": 1, "sd": "000001"}],
        "dnn": "private",
    }

    warnings = consistency_warnings(sub)

    assert warnings == [
        "DNN mismatch: SMF=internet, UE=private",
    ]


def test_qos_warnings_report_gbr_without_rates() -> None:
    sub = _submission()
    _set_complete_configs(sub)
    sub.subscriber_config["five_qi"] = 80

    warnings = consistency_warnings(sub)

    assert warnings == ["5QI 80 is GBR but no GBR rates are staged"]


def test_qos_warnings_report_non_gbr_with_rates() -> None:
    sub = _submission()
    _set_complete_configs(sub)
    sub.subscriber_config["gbr_ul_mbps"] = 1.0

    warnings = consistency_warnings(sub)

    assert warnings == ["5QI 9 is Non-GBR but GBR rates are staged"]
