from __future__ import annotations

import re
from unittest.mock import patch

import pytest
from inspect_ai.solver import TaskState
from inspect_ai.tool._tool_info import parse_tool_info

from network_deployment.prompts import build_end_to_end_prompt
from network_deployment.sandbox.state import EndToEndSubmission
from network_deployment.tools import (
    configure_amf,
    configure_gnb,
    configure_nrf,
    configure_smf,
    configure_subscriber,
    configure_ue,
    configure_upf,
    finalize_config,
)

FORBIDDEN_LEAKAGE = (
    "benchmark",
    "eval",
    "evaluation",
    "score",
    "scoring",
    "judging",
    "customer service request",
)

RUNTIME_DIAGNOSTICS = (
    "ping",
    "iperf",
    "pdu session",
    "baseline",
    "official measurement",
    "measured kpi",
    "target bounds",
)


def _assert_clean(text: str) -> None:
    lowered = text.lower()
    for term in FORBIDDEN_LEAKAGE + RUNTIME_DIAGNOSTICS:
        assert re.search(rf"\b{re.escape(term)}\b", lowered) is None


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


def test_prompt_has_no_agent_visible_leakage() -> None:
    _assert_clean(build_end_to_end_prompt())


def test_prompt_has_no_xml_section_tags() -> None:
    prompt = build_end_to_end_prompt()
    assert re.search(r"<[a-z_]+>", prompt) is None


def test_prompt_does_not_enumerate_tool_names() -> None:
    prompt = build_end_to_end_prompt()
    forbidden_tool_names = (
        "configure_nrf",
        "configure_amf",
        "configure_smf",
        "configure_upf",
        "configure_gnb",
        "configure_ue",
        "configure_subscriber",
        "finalize_config",
    )
    for name in forbidden_tool_names:
        assert name not in prompt


def test_tool_schemas_have_no_agent_visible_leakage() -> None:
    for factory in (
        configure_nrf,
        configure_amf,
        configure_smf,
        configure_upf,
        configure_gnb,
        configure_ue,
        configure_subscriber,
        finalize_config,
    ):
        info = parse_tool_info(factory())
        _assert_clean(info.description or "")
        _assert_clean(str(info.parameters.model_dump(exclude_none=True)))


@pytest.mark.asyncio
async def test_configure_return_has_no_runtime_diagnostic_leakage() -> None:
    submission = _submission()
    tool_fn = configure_nrf()
    with patch("network_deployment.tools.configure.store_as", return_value=submission):
        result = await tool_fn(plmn_mcc="999", plmn_mnc="70")
    _assert_clean(result)


@pytest.mark.asyncio
async def test_finalize_rejection_has_no_runtime_diagnostic_leakage() -> None:
    submission = _submission()
    tool_fn = finalize_config()
    with patch("network_deployment.tools.control.store_as", return_value=submission):
        with pytest.raises(Exception) as exc_info:
            await tool_fn(reasoning="Ready")
    _assert_clean(str(exc_info.value))
