"""Diagnostics for staged network-deployment component configuration."""

from __future__ import annotations

from typing import Any

from network_deployment.config import FIVE_QI_TABLE
from network_deployment.sandbox.state import EndToEndSubmission

COMPONENT_NAMES = ("nrf", "amf", "smf", "upf", "gnb", "ue", "subscriber")
DISPLAY_NAMES = {
    "nrf": "NRF",
    "amf": "AMF",
    "smf": "SMF",
    "upf": "UPF",
    "gnb": "gNB",
    "ue": "UE",
    "subscriber": "subscriber",
}


def missing_components(sub: EndToEndSubmission) -> list[str]:
    """Return display names for component configs not yet staged."""
    return [
        DISPLAY_NAMES[name]
        for name in COMPONENT_NAMES
        if getattr(sub, f"{name}_config", None) is None
    ]


def structural_validation_errors(sub: EndToEndSubmission) -> list[str]:
    """Return deploy-blocking staged-config structural errors."""
    configs: dict[str, dict[str, Any]] = {}
    errors: list[str] = []

    for name in COMPONENT_NAMES:
        cfg = getattr(sub, f"{name}_config", None)
        if cfg is None:
            errors.append(f"Missing {DISPLAY_NAMES[name]} config")
        elif not isinstance(cfg, dict):
            errors.append(f"Invalid {DISPLAY_NAMES[name]} config")
        else:
            configs[name] = cfg

    if errors:
        return errors

    return _consistency_errors(configs, include_missing=True)


def consistency_warnings(sub: EndToEndSubmission) -> list[str]:
    """Return warnings for currently staged configs without reporting missing ones."""
    configs = {
        name: cfg
        for name in COMPONENT_NAMES
        if isinstance((cfg := getattr(sub, f"{name}_config", None)), dict)
    }
    return (
        _consistency_errors(configs, include_missing=False)
        + _qos_warnings(configs)
        + _imsi_plmn_warnings(configs)
    )


def _imsi_plmn_warnings(configs: dict[str, dict[str, Any]]) -> list[str]:
    """Warn when the staged PLMN is not the prefix of the staged IMSI.

    An IMSI is MCC + MNC + MSIN, so the network's PLMN has to be the IMSI's own
    prefix or the UE cannot attach. The checks above compare PLMN between
    components and so pass happily when every component shares the same wrong
    PLMN; the failure then surfaces only as "UE PDU session not established"
    after a full deploy, with nothing pointing at the cause.
    """
    imsi = next(
        (
            value
            for name in ("ue", "subscriber")
            if name in configs
            and (value := _identity_value(configs[name], "imsi")) is not None
        ),
        None,
    )
    if not imsi:
        return []

    for name in ("ue", "amf", "gnb", "nrf"):
        plmn = _plmn(configs[name]) if name in configs else None
        if plmn is None:
            continue
        mcc, mnc = plmn
        if not imsi.startswith(mcc + mnc):
            return [
                f"staged PLMN {mcc}/{mnc} is not the prefix of IMSI {imsi}; an "
                f"IMSI is MCC+MNC+MSIN, so the UE will not attach"
            ]
        return []
    return []


def format_warnings(warnings: list[str]) -> str:
    """Format warning lines for compact agent-visible tool responses."""
    if not warnings:
        return ""
    return "\n" + "\n".join(f"Warning: {warning}." for warning in warnings)


def record_warning_count(sub: EndToEndSubmission, warnings: list[str]) -> None:
    """Record the count of current staged-config warnings."""
    sub.consistency_warning_count = len(warnings)


def record_final_preflight(sub: EndToEndSubmission, errors: list[str]) -> None:
    """Record finalization preflight evidence on the submission store."""
    sub.missing_components = missing_components(sub)
    sub.final_preflight_errors = errors
    warnings = consistency_warnings(sub)
    sub.consistency_warning_count = len(warnings)
    sub.finalize_rejected_before_deployment = bool(errors)


def _consistency_errors(
    configs: dict[str, dict[str, Any]],
    *,
    include_missing: bool,
) -> list[str]:
    errors: list[str] = []
    errors.extend(_check_consistent(
        "PLMN",
        {
            "NRF": _plmn(configs["nrf"]) if "nrf" in configs else None,
            "AMF": _plmn(configs["amf"]) if "amf" in configs else None,
            "gNB": _plmn(configs["gnb"]) if "gnb" in configs else None,
            "UE": _plmn(configs["ue"]) if "ue" in configs else None,
        },
        include_missing=include_missing,
    ))
    errors.extend(_check_consistent(
        "TAC",
        {
            "AMF": configs["amf"].get("tac") if "amf" in configs else None,
            "gNB": configs["gnb"].get("tac") if "gnb" in configs else None,
        },
        include_missing=include_missing,
    ))
    errors.extend(_check_consistent(
        "S-NSSAI",
        {
            "AMF": (
                _snssai_entries(configs["amf"], "supported_snssai")
                if "amf" in configs else None
            ),
            "SMF": (
                _snssai_entries(configs["smf"], "snssai")
                if "smf" in configs else None
            ),
            "gNB": (
                _snssai_entries(configs["gnb"], "snssai")
                if "gnb" in configs else None
            ),
            "UE": (
                _snssai_entries(configs["ue"], "snssai")
                if "ue" in configs else None
            ),
            "subscriber": (
                _subscriber_snssai(configs["subscriber"])
                if "subscriber" in configs else None
            ),
        },
        include_missing=include_missing,
    ))
    errors.extend(_check_consistent(
        "DNN",
        {
            "SMF": _dnn(configs["smf"]) if "smf" in configs else None,
            "UPF": _dnn(configs["upf"]) if "upf" in configs else None,
            "UE": _dnn(configs["ue"]) if "ue" in configs else None,
            "subscriber": (
                _dnn(configs["subscriber"]) if "subscriber" in configs else None
            ),
        },
        include_missing=include_missing,
    ))
    errors.extend(_check_consistent(
        "subnet",
        {
            "SMF": _subnet(configs["smf"]) if "smf" in configs else None,
            "UPF": _subnet(configs["upf"]) if "upf" in configs else None,
        },
        include_missing=include_missing,
    ))
    errors.extend(_identity_errors(configs, include_missing=include_missing))
    return errors


def _check_consistent(
    label: str,
    values: dict[str, Any],
    *,
    include_missing: bool,
) -> list[str]:
    compared = values if include_missing else {
        name: value for name, value in values.items() if value is not None
    }
    if len(compared) < 2:
        return []
    missing = [name for name, value in compared.items() if value is None]
    if include_missing and missing:
        return [f"Missing {label} for {', '.join(missing)}"]
    if len(set(compared.values())) > 1:
        formatted = ", ".join(f"{name}={_format_value(value)}" for name, value in compared.items())
        return [f"{label} mismatch: {formatted}"]
    return []


def _identity_errors(
    configs: dict[str, dict[str, Any]],
    *,
    include_missing: bool,
) -> list[str]:
    if not include_missing and not {"ue", "subscriber"}.issubset(configs):
        return []
    identity_errors: list[str] = []
    for field in ("imsi", "key", "opc"):
        values = {
            "UE": _identity_value(configs["ue"], field) if "ue" in configs else None,
            "subscriber": (
                _identity_value(configs["subscriber"], field)
                if "subscriber" in configs else None
            ),
        }
        if not include_missing:
            values = {name: value for name, value in values.items() if value is not None}
        if len(values) < 2:
            continue
        if any(value is None for value in values.values()) or len(set(values.values())) > 1:
            formatted = ", ".join(f"{name}={value}" for name, value in values.items())
            identity_errors.append(f"{field}: {formatted}")
    if identity_errors:
        return [f"subscriber identity mismatch: {'; '.join(identity_errors)}"]
    return []


def _qos_warnings(configs: dict[str, dict[str, Any]]) -> list[str]:
    subscriber = configs.get("subscriber")
    if not subscriber:
        return []
    try:
        five_qi = int(subscriber["five_qi"])
    except (KeyError, TypeError, ValueError):
        return []
    entry = FIVE_QI_TABLE.get(five_qi)
    if entry is None:
        return []

    gbr_ul = _as_float(subscriber.get("gbr_ul_mbps"))
    gbr_dl = _as_float(subscriber.get("gbr_dl_mbps"))
    has_gbr = (gbr_ul or 0.0) > 0 or (gbr_dl or 0.0) > 0
    if entry.resource_type == "GBR" and not has_gbr:
        return [f"5QI {five_qi} is GBR but no GBR rates are staged"]
    if entry.resource_type == "Non-GBR" and has_gbr:
        return [f"5QI {five_qi} is Non-GBR but GBR rates are staged"]
    return []


def _plmn(config: dict[str, Any]) -> tuple[str, str] | None:
    mcc = config.get("plmn_mcc")
    mnc = config.get("plmn_mnc")
    if mcc is None or mnc is None:
        return None
    return str(mcc).strip(), str(mnc).strip()


def _snssai_entries(config: dict[str, Any], key: str) -> tuple[tuple[int, str], ...] | None:
    entries = config.get(key)
    if not isinstance(entries, list) or not entries:
        return None
    normalized: list[tuple[int, str]] = []
    for entry in entries:
        if not isinstance(entry, dict) or "sst" not in entry or "sd" not in entry:
            return None
        try:
            sst = int(entry["sst"])
        except (TypeError, ValueError):
            return None
        normalized.append((sst, str(entry["sd"]).strip().lower()))
    return tuple(sorted(normalized))


def _subscriber_snssai(config: dict[str, Any]) -> tuple[tuple[int, str], ...] | None:
    if "sst" not in config or "sd" not in config:
        return None
    try:
        sst = int(config["sst"])
    except (TypeError, ValueError):
        return None
    return ((sst, str(config["sd"]).strip().lower()),)


def _dnn(config: dict[str, Any]) -> str | None:
    dnn = config.get("dnn")
    if dnn is None:
        return None
    return str(dnn).strip()


def _subnet(config: dict[str, Any]) -> str | None:
    subnet = config.get("subnet")
    if subnet is None:
        return None
    return str(subnet).strip()


def _identity_value(config: dict[str, Any], field: str) -> str | None:
    value = config.get(field)
    if value is None:
        return None
    normalized = str(value).strip()
    if field in {"key", "opc"}:
        return normalized.upper()
    return normalized


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _format_value(value: Any) -> str:
    if isinstance(value, tuple):
        if all(isinstance(item, tuple) and len(item) == 2 for item in value):
            return ",".join(f"{sst}/{sd}" for sst, sd in value)
        if len(value) == 2:
            return "/".join(str(item) for item in value)
    return str(value)
