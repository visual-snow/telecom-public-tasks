"""The gNB readiness check must prove the NGAP association, not the process.

UERANSIM makes one SCTP attempt to the AMF and does not retry. When the AMF is
not yet listening the gNB keeps running with a barred cell, so a process check
reports it healthy, the UE is started, finds no usable cell, and the deploy dies
120s later with "UE PDU session not established" pointing at nothing.

Measured 2026-07-29: a hand-verified correct configuration failed exactly this
way, and succeeded once the gNB was restarted after the AMF was listening.
"""

from __future__ import annotations

import asyncio

import pytest

from network_deployment import deployment as network

NF_CHECKS = ("_wait_for_nrf", "_wait_for_amf", "_wait_for_upf", "_wait_for_smf", "_wait_for_gnb")


def _captured_command(monkeypatch: pytest.MonkeyPatch, fn_name: str) -> list[str]:
    """Call one readiness helper and return the check command it would run."""
    seen: list[list[str]] = []

    async def fake_wait_for_nf(nf_name: str, check_cmd: list[str], timeout: float = 0.0) -> bool:
        seen.append(check_cmd)
        return True

    monkeypatch.setattr(network, "_wait_for_nf", fake_wait_for_nf)
    asyncio.run(getattr(network, fn_name)())
    assert seen, f"{fn_name} did not delegate to _wait_for_nf"
    return seen[0]


def test_gnb_check_is_not_a_process_check(monkeypatch: pytest.MonkeyPatch) -> None:
    assert "pgrep" not in " ".join(_captured_command(monkeypatch, "_wait_for_gnb"))


def test_gnb_check_reads_established_sctp_associations(monkeypatch: pytest.MonkeyPatch) -> None:
    assert "/proc/net/sctp/assocs" in " ".join(_captured_command(monkeypatch, "_wait_for_gnb"))


def test_gnb_check_targets_the_amf_ngap_port(monkeypatch: pytest.MonkeyPatch) -> None:
    # Any association at all would also be satisfied by an unrelated one.
    assert "38412" in " ".join(_captured_command(monkeypatch, "_wait_for_gnb"))


@pytest.mark.parametrize("fn_name", NF_CHECKS)
def test_no_nf_is_declared_ready_by_process_existence(
    monkeypatch: pytest.MonkeyPatch, fn_name: str
) -> None:
    # The gNB was the only NF checked by process existence while every other one
    # asserted a working surface; that asymmetry was the bug.
    assert "pgrep" not in " ".join(_captured_command(monkeypatch, fn_name))
