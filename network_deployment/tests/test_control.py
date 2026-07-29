"""Tests for end-to-end control tools."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from inspect_ai.solver import TaskState
from inspect_ai.tool import ToolError

from network_deployment.sandbox.state import EndToEndSubmission
from network_deployment.tools.control import finalize_config


def _make_submission() -> EndToEndSubmission:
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


@pytest.mark.asyncio
async def test_finalize_config_rejects_missing_components_without_submitting() -> None:
    submission = _make_submission()
    tool_fn = finalize_config()

    with patch("network_deployment.tools.control.store_as", return_value=submission):
        with pytest.raises(ToolError) as exc_info:
            await tool_fn(reasoning="Ready.")

    assert "Cannot finalize" in str(exc_info.value)
    assert "Missing NRF config" in str(exc_info.value)
    assert submission.submitted is False
    assert submission.finalize_rejected_before_deployment is True
    assert "Missing NRF config" in submission.final_preflight_errors
    assert "NRF" in submission.missing_components


@pytest.mark.asyncio
async def test_finalize_config_rejects_mismatched_components_without_submitting() -> None:
    submission = _make_submission()
    _set_complete_configs(submission)
    submission.ue_config["dnn"] = "private"
    tool_fn = finalize_config()

    with patch("network_deployment.tools.control.store_as", return_value=submission):
        with pytest.raises(ToolError) as exc_info:
            await tool_fn(reasoning="Ready.")

    assert "DNN mismatch" in str(exc_info.value)
    assert submission.submitted is False
    assert submission.finalize_rejected_before_deployment is True
    assert any("DNN mismatch" in error for error in submission.final_preflight_errors)


@pytest.mark.asyncio
async def test_finalize_config_marks_submission_submitted_after_preflight_passes() -> None:
    submission = _make_submission()
    _set_complete_configs(submission)
    tool_fn = finalize_config()

    with patch("network_deployment.tools.control.store_as", return_value=submission):
        result = await tool_fn(reasoning="  Configured QoS and mobility settings.  ")

    assert getattr(submission, "submitted", False) is True
    assert submission.reasoning == "Configured QoS and mobility settings."
    assert submission.finalize_rejected_before_deployment is False
    assert submission.final_preflight_errors == []
    assert result == (
        "Configuration accepted for deployment. Staged components: NRF, AMF, "
        "SMF, UPF, gNB, UE, subscriber."
    )
