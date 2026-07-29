"""A staged PLMN that the IMSI does not belong to must be warned about.

An IMSI is MCC + MNC + MSIN, so the network's PLMN has to be the IMSI's own
prefix or the UE cannot attach and no PDU session is ever established. The
consistency checks covered PLMN agreement *between* components but never
against the IMSI, so a config could be internally consistent, pass structural
validation, deploy, and then fail with "UE PDU session not established" and no
indication why.

Measured 2026-07-29: qwen3.7-flash chose a mismatched PLMN on 8 of 8 samples
and was never told.
"""

from __future__ import annotations

from network_deployment.sandbox.state import EndToEndSubmission
from network_deployment.tools.staged_config import consistency_warnings

IMSI = "999700000000001"  # MCC 999, MNC 70


def _submission(mcc: str, mnc: str) -> EndToEndSubmission:
    sub = EndToEndSubmission()
    sub.ue_config = {"plmn_mcc": mcc, "plmn_mnc": mnc, "imsi": IMSI}
    return sub


def _mentions_imsi(warnings: list[str]) -> bool:
    return any("IMSI" in w for w in warnings)


def test_warns_when_the_plmn_is_not_the_imsi_prefix() -> None:
    assert _mentions_imsi(consistency_warnings(_submission("999", "01")))


def test_silent_when_the_plmn_is_the_imsi_prefix() -> None:
    assert not _mentions_imsi(consistency_warnings(_submission("999", "70")))


def test_warns_on_a_wrong_mcc_too() -> None:
    assert _mentions_imsi(consistency_warnings(_submission("001", "01")))


def test_handles_a_three_digit_mnc() -> None:
    sub = EndToEndSubmission()
    sub.ue_config = {"plmn_mcc": "999", "plmn_mnc": "700", "imsi": IMSI}
    assert not _mentions_imsi(consistency_warnings(sub))


def test_silent_when_no_imsi_is_staged_yet() -> None:
    sub = EndToEndSubmission()
    sub.ue_config = {"plmn_mcc": "999", "plmn_mnc": "01"}
    assert not _mentions_imsi(consistency_warnings(sub))


def test_also_checks_the_subscriber_config() -> None:
    sub = EndToEndSubmission()
    sub.amf_config = {"plmn_mcc": "999", "plmn_mnc": "01"}
    sub.subscriber_config = {"imsi": IMSI}
    assert _mentions_imsi(consistency_warnings(sub))
