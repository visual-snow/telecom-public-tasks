"""Tests for network_deployment tool schemas and coercion."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import pytest
from inspect_ai.solver import TaskState
from inspect_ai.tool._tool_info import parse_tool_info

from network_deployment.sandbox.state import EndToEndSubmission
from network_deployment.tools import (
    configure_amf,
    configure_gnb,
    configure_nrf,
    configure_smf,
    configure_subscriber,
    configure_ue,
    configure_upf,
)

AGENT_VISIBLE_FORBIDDEN = {
    "benchmark",
    "eval",
    "evaluation",
    "score",
    "scoring",
    "judging",
}


def _assert_no_defaults(schema: dict[str, Any]) -> None:
    assert "default" not in schema
    for value in schema.values():
        if isinstance(value, dict):
            _assert_no_defaults(value)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    _assert_no_defaults(item)


def _assert_strict_objects(schema: dict[str, Any]) -> None:
    if schema.get("type") == "object":
        assert schema.get("additionalProperties") is False
        properties = schema.get("properties", {})
        assert set(schema.get("required", [])) == set(properties)
    for value in schema.values():
        if isinstance(value, dict):
            _assert_strict_objects(value)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    _assert_strict_objects(item)


def test_tool_schemas_are_openai_strict_compatible() -> None:
    """OpenAI strict tools require every property to be listed in required."""
    for factory in (
        configure_nrf,
        configure_amf,
        configure_smf,
        configure_upf,
        configure_gnb,
        configure_ue,
        configure_subscriber,
    ):
        info = parse_tool_info(factory())
        schema = info.parameters.model_dump(exclude_none=True)
        properties = schema["properties"]

        assert set(schema["required"]) == set(properties), info.name
        _assert_no_defaults(schema)
        _assert_strict_objects(schema)


def test_tool_descriptions_have_no_agent_visible_leakage() -> None:
    for factory in (
        configure_nrf,
        configure_amf,
        configure_smf,
        configure_upf,
        configure_gnb,
        configure_ue,
        configure_subscriber,
    ):
        info = parse_tool_info(factory())
        blob = " ".join(
            [
                info.name,
                info.description or "",
                str(info.parameters.model_dump(exclude_none=True)),
            ]
        ).lower()
        for forbidden in AGENT_VISIBLE_FORBIDDEN:
            assert forbidden not in blob, info.name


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


@pytest.mark.asyncio
async def test_configure_subscriber_accepts_numeric_strings_and_none_like_gbr() -> None:
    submission = _make_submission()
    tool_fn = configure_subscriber()

    with patch("network_deployment.tools.configure.store_as", return_value=submission):
        await tool_fn(
            imsi="999700000000001",
            key="465B5CE8B199B49FAA5F0A2EE238A6BC",
            opc="E8ED289DEBA952E4283B54E88E6183CA",
            five_qi=9,
            arp_priority=9,
            ambr_ul_mbps="0.8",
            ambr_dl_mbps="1.0",
            sst=1,
            sd="000001",
            dnn="internet",
            gbr_ul_mbps="None",
            gbr_dl_mbps="",
        )

    assert submission.subscriber_config is not None
    assert submission.subscriber_config["ambr_ul_mbps"] == pytest.approx(0.8)
    assert submission.subscriber_config["ambr_dl_mbps"] == pytest.approx(1.0)
    assert "gbr_ul_mbps" not in submission.subscriber_config
    assert "gbr_dl_mbps" not in submission.subscriber_config


@pytest.mark.asyncio
async def test_configure_smf_returns_compact_staged_message() -> None:
    submission = _make_submission()
    tool_fn = configure_smf()

    with patch("network_deployment.tools.configure.store_as", return_value=submission):
        result = await tool_fn(
            dnn="internet",
            subnet="10.45.0.0/16",
            sst=1,
            sd="000001",
        )

    assert result == "SMF staged: DNN=internet, subnet=10.45.0.0/16, S-NSSAI=1/000001."


@pytest.mark.asyncio
async def test_configure_ue_warns_about_staged_dnn_mismatch() -> None:
    submission = _make_submission()
    submission.smf_config = {
        "dnn": "internet",
        "subnet": "10.45.0.0/16",
        "snssai": [{"sst": 1, "sd": "000001"}],
    }
    tool_fn = configure_ue()

    with patch("network_deployment.tools.configure.store_as", return_value=submission):
        result = await tool_fn(
            imsi="999700000000001",
            key="465B5CE8B199B49FAA5F0A2EE238A6BC",
            opc="E8ED289DEBA952E4283B54E88E6183CA",
            plmn_mcc="999",
            plmn_mnc="70",
            sst=1,
            sd="000001",
            dnn="private",
        )

    assert "UE staged:" in result
    assert "Warning: DNN mismatch: SMF=internet, UE=private." in result


@pytest.mark.asyncio
async def test_configure_subscriber_warns_when_gbr_5qi_has_zero_gbr_rates() -> None:
    submission = _make_submission()
    tool_fn = configure_subscriber()

    with patch("network_deployment.tools.configure.store_as", return_value=submission):
        result = await tool_fn(
            imsi="999700000000001",
            key="465B5CE8B199B49FAA5F0A2EE238A6BC",
            opc="E8ED289DEBA952E4283B54E88E6183CA",
            five_qi=80,
            arp_priority=1,
            ambr_ul_mbps=8.0,
            ambr_dl_mbps=8.0,
            sst=1,
            sd="000001",
            dnn="internet",
            gbr_ul_mbps=0.0,
            gbr_dl_mbps=0.0,
        )

    assert "Warning: 5QI 80 is GBR but no GBR rates are staged." in result
    assert submission.consistency_warning_count == 1
