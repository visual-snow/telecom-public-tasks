"""Agent tools for staging and finalizing a network configuration.

Each tool validates semantic parameters and stores them in EndToEndSubmission.
No YAML is written here — compilation happens in the scorer's deploy callback.
"""

from __future__ import annotations

import re
from ipaddress import ip_network
from typing import Any

from inspect_ai.tool import ToolError, tool
from inspect_ai.util import store_as

from network_deployment.state import EndToEndSubmission
from network_deployment.validation import (
    COMPONENT_NAMES,
    DISPLAY_NAMES,
    consistency_warnings,
    format_warnings,
    structural_validation_errors,
)


def _store():
    return store_as(EndToEndSubmission)


def _staged_response(submission: EndToEndSubmission, message: str) -> str:
    return message + format_warnings(consistency_warnings(submission))


def _snssai_label(sst: int, sd: str) -> str:
    return f"{int(sst)}/{str(sd).strip()}"


def _validate_plmn(mcc: str, mnc: str) -> None:
    if not isinstance(mcc, str) or len(mcc) != 3 or not mcc.isdigit():
        raise ToolError(f"MCC must be a 3-digit string, got '{mcc}'")
    if not isinstance(mnc, str) or len(mnc) not in (2, 3) or not mnc.isdigit():
        raise ToolError(f"MNC must be a 2- or 3-digit string, got '{mnc}'")


def _validate_imsi(imsi: str) -> None:
    if not isinstance(imsi, str) or not re.fullmatch(r"\d{14,15}", imsi.strip()):
        raise ToolError(f"IMSI must be a 14-15 digit string, got {imsi!r}")


def _validate_key(value: str, name: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{32}", value.strip()):
        raise ToolError(f"{name} must be 32 hexadecimal characters")
    return value.strip().upper()


def _validate_subnet(subnet: str) -> str:
    try:
        network = ip_network(subnet, strict=False)
    except ValueError as exc:
        raise ToolError(f"subnet must be valid CIDR notation, got {subnet!r}") from exc
    if network.version != 4:
        raise ToolError("subnet must be IPv4")
    return str(network)


def _snssai_list(sst: int, sd: str) -> list[dict[str, int | str]]:
    sst = int(sst)
    if sst < 0 or sst > 255:
        raise ToolError(f"SST must be 0-255, got {sst}")
    if not isinstance(sd, str) or not sd.strip():
        raise ToolError("SD must be a non-empty string")
    return [{"sst": sst, "sd": sd.strip()}]


def _parse_positive_float(value: float | str, name: str) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ToolError(f"{name} must be a number, got {value!r}") from exc
    if parsed <= 0:
        raise ToolError(f"{name} must be positive, got {parsed}")
    return parsed


def _parse_nonnegative_float(value: float | str, name: str) -> float:
    if isinstance(value, str) and value.strip().lower() in {"", "none", "null", "n/a"}:
        return 0.0
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ToolError(f"{name} must be a number or 0 for not applicable, got {value!r}") from exc
    if parsed < 0:
        raise ToolError(f"{name} must be non-negative, got {parsed}")
    return parsed


# ── Tool 1: configure_nrf ────────────────────────────────────────────────────


@tool
def configure_nrf():
    """Stage NRF discovery configuration with the serving PLMN identity."""

    async def execute(
        plmn_mcc: str,
        plmn_mnc: str,
    ) -> str:
        """Stage NRF configuration parameters.

        Args:
            plmn_mcc: Mobile Country Code for the serving PLMN (3-digit string).
            plmn_mnc: Mobile Network Code for the serving PLMN (2-3 digit string).

        Returns:
            Confirmation of staged NRF configuration and any current warnings.
        """
        _validate_plmn(plmn_mcc, plmn_mnc)

        submission = _store()
        submission.nrf_config = {
            "plmn_mcc": plmn_mcc,
            "plmn_mnc": plmn_mnc,
        }
        return _staged_response(
            submission,
            f"NRF staged: PLMN={plmn_mcc}/{plmn_mnc}, SBI port=7777.",
        )

    return execute


# ── Tool 2: configure_amf ────────────────────────────────────────────────────


@tool
def configure_amf():
    """Stage AMF mobility configuration for PLMN, TAC, and allowed slice."""

    async def execute(
        plmn_mcc: str,
        plmn_mnc: str,
        tac: int,
        sst: int,
        sd: str,
    ) -> str:
        """Stage AMF configuration parameters.

        Args:
            plmn_mcc: Mobile Country Code. Must match NRF, gNB, and UE.
            plmn_mnc: Mobile Network Code. Must match NRF, gNB, and UE.
            tac: Tracking Area Code. Must match gNB.
            sst: S-NSSAI Slice/Service Type. Must match SMF, gNB, UE, and subscriber.
            sd: S-NSSAI Slice Differentiator. Must match SMF, gNB, UE, and subscriber.

        Returns:
            Confirmation of staged AMF configuration and any current warnings.
        """
        _validate_plmn(plmn_mcc, plmn_mnc)
        tac = int(tac)
        if tac < 1:
            raise ToolError(f"TAC must be a positive integer, got {tac}")
        validated_snssai = _snssai_list(sst, sd)

        submission = _store()
        submission.amf_config = {
            "plmn_mcc": plmn_mcc,
            "plmn_mnc": plmn_mnc,
            "tac": tac,
            "supported_snssai": validated_snssai,
        }
        return _staged_response(
            submission,
            (
                f"AMF staged: PLMN={plmn_mcc}/{plmn_mnc}, TAC={tac}, "
                f"S-NSSAI={_snssai_label(sst, sd)}."
            ),
        )

    return execute


# ── Tool 3: configure_smf ────────────────────────────────────────────────────


@tool
def configure_smf():
    """Stage SMF session-management config for DNN, UE address pool, and slice."""

    async def execute(
        dnn: str,
        subnet: str,
        sst: int,
        sd: str,
    ) -> str:
        """Stage SMF configuration parameters.

        Args:
            dnn: Data Network Name for PDU sessions. Must match UPF, UE, and subscriber.
            subnet: UE address pool (e.g. "10.45.0.0/16"). Must match UPF.
            sst: S-NSSAI Slice/Service Type. Must match AMF, gNB, UE, and subscriber.
            sd: S-NSSAI Slice Differentiator. Must match AMF, gNB, UE, and subscriber.

        Returns:
            Confirmation of staged SMF configuration and any current warnings.
        """
        if not isinstance(dnn, str) or not dnn.strip():
            raise ToolError("DNN must be a non-empty string")
        subnet = _validate_subnet(subnet)
        validated_snssai = _snssai_list(sst, sd)

        submission = _store()
        submission.smf_config = {
            "dnn": dnn.strip(),
            "subnet": subnet,
            "snssai": validated_snssai,
        }
        return _staged_response(
            submission,
            (
                f"SMF staged: DNN={dnn.strip()}, subnet={subnet}, "
                f"S-NSSAI={_snssai_label(sst, sd)}."
            ),
        )

    return execute


# ── Tool 4: configure_upf ────────────────────────────────────────────────────


@tool
def configure_upf():
    """Stage UPF user-plane configuration for DNN and UE address pool."""

    async def execute(
        dnn: str,
        subnet: str,
    ) -> str:
        """Stage UPF configuration parameters.

        Args:
            dnn: Data Network Name. Must match SMF, UE, and subscriber.
            subnet: UE address pool in CIDR notation. Must match SMF configuration.

        Returns:
            Confirmation of staged UPF configuration and any current warnings.
        """
        if not isinstance(dnn, str) or not dnn.strip():
            raise ToolError("DNN must be a non-empty string")
        subnet = _validate_subnet(subnet)

        submission = _store()
        submission.upf_config = {
            "dnn": dnn.strip(),
            "subnet": subnet,
        }
        return _staged_response(
            submission,
            f"UPF staged: DNN={dnn.strip()}, subnet={subnet}.",
        )

    return execute


# ── Tool 5: configure_gnb ────────────────────────────────────────────────────


@tool
def configure_gnb():
    """Stage gNB radio-access configuration for PLMN, TAC, and allowed slice."""

    async def execute(
        plmn_mcc: str,
        plmn_mnc: str,
        tac: int,
        sst: int,
        sd: str,
    ) -> str:
        """Stage gNB configuration parameters.

        Args:
            plmn_mcc: Mobile Country Code. Must match NRF, AMF, and UE.
            plmn_mnc: Mobile Network Code. Must match NRF, AMF, and UE.
            tac: Tracking Area Code. Must match AMF.
            sst: S-NSSAI Slice/Service Type. Must match AMF, SMF, UE, and subscriber.
            sd: S-NSSAI Slice Differentiator. Must match AMF, SMF, UE, and subscriber.

        Returns:
            Confirmation of staged gNB configuration and any current warnings.
        """
        _validate_plmn(plmn_mcc, plmn_mnc)
        tac = int(tac)
        if tac < 1:
            raise ToolError(f"TAC must be a positive integer, got {tac}")
        validated_snssai = _snssai_list(sst, sd)

        submission = _store()
        submission.gnb_config = {
            "plmn_mcc": plmn_mcc,
            "plmn_mnc": plmn_mnc,
            "tac": tac,
            "snssai": validated_snssai,
        }
        return _staged_response(
            submission,
            (
                f"gNB staged: PLMN={plmn_mcc}/{plmn_mnc}, TAC={tac}, "
                f"S-NSSAI={_snssai_label(sst, sd)}."
            ),
        )

    return execute


# ── Tool 6: configure_ue ─────────────────────────────────────────────────────


@tool
def configure_ue():
    """Stage UE configuration with subscriber identity and PDU session parameters."""

    async def execute(
        imsi: str,
        key: str,
        opc: str,
        plmn_mcc: str,
        plmn_mnc: str,
        sst: int,
        sd: str,
        dnn: str,
    ) -> str:
        """Stage UE configuration parameters.

        Args:
            imsi: IMSI (14-15 digits, e.g. "999700000000001").
            key: Subscriber authentication key (32 hex chars).
            opc: OPc derived operator key (32 hex chars).
            plmn_mcc: Mobile Country Code. Must match NRF, AMF, and gNB.
            plmn_mnc: Mobile Network Code. Must match NRF, AMF, and gNB.
            sst: S-NSSAI Slice/Service Type. Must match AMF, SMF, gNB, and subscriber.
            sd: S-NSSAI Slice Differentiator. Must match AMF, SMF, gNB, and subscriber.
            dnn: Data Network Name. Must match SMF, UPF, and subscriber.

        Returns:
            Confirmation of staged UE configuration and any current warnings.
        """
        _validate_imsi(imsi)
        key = _validate_key(key, "key")
        opc = _validate_key(opc, "opc")
        _validate_plmn(plmn_mcc, plmn_mnc)
        validated_snssai = _snssai_list(sst, sd)
        if not isinstance(dnn, str) or not dnn.strip():
            raise ToolError("DNN must be a non-empty string")

        submission = _store()
        submission.ue_config = {
            "imsi": imsi.strip(),
            "key": key,
            "opc": opc,
            "plmn_mcc": plmn_mcc,
            "plmn_mnc": plmn_mnc,
            "snssai": validated_snssai,
            "dnn": dnn.strip(),
        }
        return _staged_response(
            submission,
            (
                f"UE staged: IMSI={imsi.strip()}, PLMN={plmn_mcc}/{plmn_mnc}, "
                f"S-NSSAI={_snssai_label(sst, sd)}, DNN={dnn.strip()}."
            ),
        )

    return execute


# ── Tool 7: configure_subscriber ─────────────────────────────────────────────


@tool
def configure_subscriber():
    """Stage subscriber database provisioning and QoS profile."""

    async def execute(
        imsi: str,
        key: str,
        opc: str,
        five_qi: int,
        arp_priority: int,
        ambr_ul_mbps: float | str,
        ambr_dl_mbps: float | str,
        sst: int,
        sd: str,
        dnn: str,
        gbr_ul_mbps: float | str,
        gbr_dl_mbps: float | str,
    ) -> str:
        """Stage subscriber QoS profile parameters.

        Args:
            imsi: IMSI (14-15 digits). Must match UE configuration.
            key: Authentication key (32 hex chars). Must match UE.
            opc: OPc key (32 hex chars). Must match UE.
            five_qi: 5QI value (1-255) for the service QoS flow.
            arp_priority: ARP priority level (1-15, lower = higher priority).
            ambr_ul_mbps: Aggregate max uplink rate in Mbps.
            ambr_dl_mbps: Aggregate max downlink rate in Mbps.
            sst: Slice/Service Type. Must match AMF, SMF, gNB, and UE.
            sd: Slice Differentiator. Must match AMF, SMF, gNB, and UE.
            dnn: Data Network Name. Must match SMF, UPF, and UE.
            gbr_ul_mbps: Guaranteed uplink rate in Mbps; use 0 for no GBR.
            gbr_dl_mbps: Guaranteed downlink rate in Mbps; use 0 for no GBR.

        Returns:
            Confirmation of staged subscriber configuration and any current warnings.
        """
        _validate_imsi(imsi)
        key = _validate_key(key, "key")
        opc = _validate_key(opc, "opc")
        try:
            five_qi = int(five_qi)
        except (TypeError, ValueError) as exc:
            raise ToolError(f"5QI must be an integer, got {five_qi!r}") from exc
        if not 1 <= five_qi <= 255:
            raise ToolError(f"5QI must be between 1 and 255, got {five_qi}")
        arp_priority = int(arp_priority)
        if arp_priority < 1 or arp_priority > 15:
            raise ToolError(f"arp_priority must be 1-15, got {arp_priority}")
        ambr_ul_mbps = _parse_positive_float(ambr_ul_mbps, "ambr_ul_mbps")
        ambr_dl_mbps = _parse_positive_float(ambr_dl_mbps, "ambr_dl_mbps")
        gbr_ul_mbps = _parse_nonnegative_float(gbr_ul_mbps, "gbr_ul_mbps")
        gbr_dl_mbps = _parse_nonnegative_float(gbr_dl_mbps, "gbr_dl_mbps")
        if not isinstance(dnn, str) or not dnn.strip():
            raise ToolError("DNN must be a non-empty string")

        config: dict[str, Any] = {
            "imsi": imsi.strip(),
            "key": key,
            "opc": opc,
            "five_qi": five_qi,
            "arp_priority": arp_priority,
            "ambr_ul_mbps": ambr_ul_mbps,
            "ambr_dl_mbps": ambr_dl_mbps,
            "sst": int(sst),
            "sd": str(sd),
            "dnn": dnn.strip(),
        }
        if gbr_ul_mbps > 0:
            config["gbr_ul_mbps"] = gbr_ul_mbps
        if gbr_dl_mbps > 0:
            config["gbr_dl_mbps"] = gbr_dl_mbps

        submission = _store()
        submission.subscriber_config = config
        return _staged_response(
            submission,
            (
                f"Subscriber staged: IMSI={imsi.strip()}, 5QI={five_qi}, "
                f"ARP={arp_priority}, AMBR UL/DL={ambr_ul_mbps}/{ambr_dl_mbps} Mbps."
            ),
        )

    return execute


@tool
def finalize_config():
    """Accept the staged network configuration for deployment."""

    async def execute(reasoning: str) -> str:
        """Accept the staged network configuration.

        Args:
            reasoning: Brief explanation of what was configured and why.

        Returns:
            Confirmation that staged configuration is accepted.
        """
        if not isinstance(reasoning, str) or not reasoning.strip():
            raise ToolError("reasoning must be a non-empty string")

        submission = _store()
        errors = structural_validation_errors(submission)
        if errors:
            submission.submitted = False
            raise ToolError("Cannot finalize: " + "; ".join(errors))

        submission.submitted = True
        submission.reasoning = reasoning.strip()
        staged = ", ".join(DISPLAY_NAMES[name] for name in COMPONENT_NAMES)
        return f"Configuration accepted for deployment. Staged components: {staged}."

    return execute
