"""Deploy the submitted Open5GS configuration and measure it."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from ipaddress import ip_network
from typing import Any

from inspect_ai.solver import TaskState
from inspect_ai.util import sandbox

from network_deployment.compiler import (
    compile_amf,
    compile_gnb,
    compile_nrf,
    compile_smf,
    compile_ue,
    compile_upf,
)
from network_deployment.config import (
    NF_HEALTH_POLL_S,
    NF_HEALTH_TIMEOUT_S,
    UPF_OGSTUN_WAIT_S,
)
from network_deployment.measurement import MeasurementError, measure_network
from network_deployment.state import EndToEndSubmission

logger = logging.getLogger(__name__)

_EXPECTED_DEPLOY_ERRORS = (OSError, RuntimeError, TimeoutError)
_REQUIRED_NFS = ("nrf", "amf", "smf", "upf", "gnb", "ue")
_SUPPORT_NFS = ("ausf", "udm", "udr", "pcf", "bsf", "nssf")
_SUPPORT_NF_RESTART_GRACE_S = 5.0


class DeploymentFailed(RuntimeError):
    """Expected sandbox failure that should zero-score the run."""

    def __init__(self, message: str, *, stage: str) -> None:
        super().__init__(message)
        self.stage = stage

    @classmethod
    def from_exception(
        cls,
        message: str,
        exc: BaseException,
        *,
        stage: str,
    ) -> "DeploymentFailed":
        detail = str(exc) or exc.__class__.__name__
        return cls(f"{message}: {detail}", stage=stage)


def _mbps_to_unit(mbps: float) -> tuple[float | int, int]:
    """Convert Mbps to Open5GS's value/unit encoding."""
    for divisor, unit in ((1000, 3), (1, 2), (0.001, 1), (0.000001, 0)):
        value = mbps / divisor
        if value >= 1:
            return (int(value) if value.is_integer() else round(value, 2), unit)
    return 0, 0


# ── Pure builders ─────────────────────────────────────────────────────────────


def collect_compiled_configs(
    nrf: dict[str, Any] | None,
    amf: dict[str, Any] | None,
    smf: dict[str, Any] | None,
    upf: dict[str, Any] | None,
    gnb: dict[str, Any] | None,
    ue: dict[str, Any] | None,
) -> dict[str, str]:
    """Compile each provided component config to a YAML string."""
    yaml_by_nf: dict[str, str] = {}
    if nrf:
        yaml_by_nf["nrf"] = compile_nrf(nrf)
    if amf:
        yaml_by_nf["amf"] = compile_amf(amf)
    if smf:
        yaml_by_nf["smf"] = compile_smf(smf)
    if upf:
        yaml_by_nf["upf"] = compile_upf(upf)
    if gnb:
        yaml_by_nf["gnb"] = compile_gnb(gnb)
    if ue:
        yaml_by_nf["ue"] = compile_ue(ue)
    return yaml_by_nf


def build_subscriber_doc(config: dict[str, Any]) -> str:
    """Build a mongosh upsert command for the subscriber."""
    imsi = config["imsi"]
    five_qi = config["five_qi"]
    arp_priority = config.get("arp_priority", 1)
    sst = config.get("sst", 1)
    sd = str(config.get("sd", "000001"))
    dnn = config.get("dnn", "internet")

    ul_val, ul_unit = _mbps_to_unit(config.get("ambr_ul_mbps", 1.0))
    dl_val, dl_unit = _mbps_to_unit(config.get("ambr_dl_mbps", 1.0))

    qos: dict[str, Any] = {
        "index": five_qi,
        "arp": {
            "priority_level": arp_priority,
            "pre_emption_capability": 1,
            "pre_emption_vulnerability": 1,
        },
    }
    if config.get("gbr_ul_mbps") is not None or config.get("gbr_dl_mbps") is not None:
        gbr: dict[str, Any] = {}
        if config.get("gbr_ul_mbps") is not None:
            v, u = _mbps_to_unit(config["gbr_ul_mbps"])
            gbr["uplink"] = {"value": v, "unit": u}
        if config.get("gbr_dl_mbps") is not None:
            v, u = _mbps_to_unit(config["gbr_dl_mbps"])
            gbr["downlink"] = {"value": v, "unit": u}
        qos["gbr"] = gbr

    doc = {
        "imsi": imsi,
        "msisdn": [],
        "imeisv": [],
        "mme_host": [],
        "mme_realm": [],
        "purge_flag": [],
        "security": {"k": config["key"], "amf": "8000", "op": None, "opc": config["opc"]},
        "ambr": {
            "downlink": {"value": dl_val, "unit": dl_unit},
            "uplink": {"value": ul_val, "unit": ul_unit},
        },
        "slice": [
            {
                "sst": sst,
                "sd": sd,
                "default_indicator": True,
                "session": [
                    {
                        "name": dnn,
                        "type": 3,
                        "dnn": dnn,
                        "qos": qos,
                        "ambr": {
                            "downlink": {"value": dl_val, "unit": dl_unit},
                            "uplink": {"value": ul_val, "unit": ul_unit},
                        },
                    }
                ],
            }
        ],
        "access_restriction_data": 32,
        "subscriber_status": 0,
        "network_access_mode": 0,
    }
    doc_json = json.dumps(doc)
    return (
        f"db.subscribers.updateOne("
        f"{{imsi: '{imsi}'}}, "
        f"{{$set: {doc_json}}}, "
        f"{{upsert: true}})"
    )


def derive_upf_dataplane_command(upf_config: dict[str, Any]) -> str:
    """Build the iptables/ogstun setup command from the UPF subnet."""
    subnet = upf_config["subnet"]
    network = ip_network(subnet, strict=False)
    gateway_ip = f"{network.network_address + 1}/{network.prefixlen}"
    return (
        f"ip addr add {gateway_ip} dev ogstun 2>/dev/null || true; "
        f"ip link set ogstun up; "
        f"iptables -t nat -A POSTROUTING -s {subnet} -o eth0 -j MASQUERADE; "
        f"iptables -A FORWARD -i ogstun -o eth0 -j ACCEPT; "
        f"iptables -A FORWARD -i eth0 -o ogstun -m state --state RELATED,ESTABLISHED -j ACCEPT"
    )


# ── Side-effect stages ────────────────────────────────────────────────────────


async def write_component_configs(yaml_by_nf: dict[str, str]) -> None:
    """Write each compiled YAML into the matching NF sandbox."""
    missing = set(_REQUIRED_NFS) - yaml_by_nf.keys()
    if missing:
        logger.warning(
            "Missing configs for: %s - network may not boot",
            ", ".join(sorted(missing)),
        )
    for nf_name, yaml_content in yaml_by_nf.items():
        path = f"/etc/open5gs/agent-config/{nf_name}.yaml"
        nf_sandbox = sandbox(nf_name)
        try:
            await nf_sandbox.write_file(path, yaml_content)
        except _EXPECTED_DEPLOY_ERRORS as exc:
            raise DeploymentFailed.from_exception(
                f"failed to write {nf_name} config",
                exc,
                stage="config_write",
            ) from exc
        logger.info("[%s] Config written (%d bytes)", nf_name, len(yaml_content))


async def provision_subscriber(subscriber_config: dict[str, Any]) -> None:
    """Upsert the agent-provided subscriber into MongoDB."""
    mongosh_eval = build_subscriber_doc(subscriber_config)
    mongo = sandbox("mongo")
    try:
        result = await mongo.exec(
            ["mongosh", "open5gs", "--quiet", "--eval", mongosh_eval],
            timeout=15,
        )
    except _EXPECTED_DEPLOY_ERRORS as exc:
        raise DeploymentFailed.from_exception(
            "subscriber provisioning failed",
            exc,
            stage="subscriber_provisioning",
        ) from exc
    if not result.success:
        raise DeploymentFailed(
            f"subscriber provisioning failed: {result.stderr or result.stdout}",
            stage="subscriber_provisioning",
        )
    logger.info("Subscriber provisioned: IMSI=%s", subscriber_config["imsi"])


async def configure_upf_dataplane(upf_config: dict[str, Any]) -> None:
    """Bring ogstun up, attach NAT/forwarding once it appears."""
    upf = sandbox("upf")
    for _ in range(UPF_OGSTUN_WAIT_S):
        check = await upf.exec(["ip", "link", "show", "ogstun"], timeout=5)
        if check.success:
            break
        await asyncio.sleep(1)
    else:
        raise DeploymentFailed(
            f"UPF ogstun interface did not appear within {UPF_OGSTUN_WAIT_S}s",
            stage="upf_dataplane",
        )
    setup_cmd = derive_upf_dataplane_command(upf_config)
    try:
        result = await upf.exec(["sh", "-c", setup_cmd], timeout=10)
    except _EXPECTED_DEPLOY_ERRORS as exc:
        raise DeploymentFailed.from_exception(
            "failed to configure UPF ogstun interface",
            exc,
            stage="upf_dataplane",
        ) from exc
    if not result.success:
        raise DeploymentFailed(
            f"UPF ogstun setup failed: {result.stderr}",
            stage="upf_dataplane",
        )
    logger.info("UPF ogstun configured for subnet %s", upf_config["subnet"])


# ── NF health waits ───────────────────────────────────────────────────────────


async def _wait_for_nf(
    nf_name: str,
    check_cmd: list[str],
    timeout: float = NF_HEALTH_TIMEOUT_S,
) -> bool:
    """Poll until an NF health check passes."""
    nf_sandbox = sandbox(nf_name)
    elapsed = 0.0
    while elapsed < timeout:
        result = await nf_sandbox.exec(check_cmd, timeout=10)
        if result.success:
            logger.info("[%s] healthy after %.0fs", nf_name, elapsed)
            return True
        await asyncio.sleep(NF_HEALTH_POLL_S)
        elapsed += NF_HEALTH_POLL_S
    logger.warning("[%s] did not become healthy within %.0fs", nf_name, timeout)
    return False


async def _wait_for_nrf() -> bool:
    return await _wait_for_nf(
        "nrf",
        ["curl", "-sf", "--http2-prior-knowledge",
         "http://localhost:7777/nnrf-nfm/v1/nf-instances"],
    )


async def _wait_for_amf() -> bool:
    return await _wait_for_nf(
        "amf",
        ["sh", "-c", "grep -q 38412 /proc/net/sctp/eps"],
    )


async def _wait_for_upf() -> bool:
    return await _wait_for_nf("upf", ["ip", "link", "show", "ogstun"])


async def _wait_for_smf() -> bool:
    return await _wait_for_nf(
        "smf",
        ["sh", "-c", "ss -ulnp | grep -q 8805"],
    )


async def _wait_for_gnb() -> bool:
    """Wait for the gNB's NGAP association to the AMF."""
    return await _wait_for_nf(
        "gnb",
        ["sh", "-c", "grep -q ' 38412 ' /proc/net/sctp/assocs"],
    )


async def _wait_for_ue() -> bool:
    """Wait for UE PDU session — uesimtun0 with an IPv4 address."""
    ue_sandbox = sandbox("ue")
    elapsed = 0.0
    while elapsed < NF_HEALTH_TIMEOUT_S:
        result = await ue_sandbox.exec(["ip", "addr", "show", "uesimtun0"], timeout=5)
        if result.success and re.search(r"inet \d+\.\d+\.\d+\.\d+", result.stdout):
            logger.info("[ue] PDU session active after %.0fs", elapsed)
            return True
        await asyncio.sleep(NF_HEALTH_POLL_S)
        elapsed += NF_HEALTH_POLL_S
    logger.warning("[ue] PDU session not established within %.0fs", NF_HEALTH_TIMEOUT_S)
    return False


async def _restart_support_nfs() -> None:
    """Bounce the support NFs so they connect to a freshly-booted NRF."""
    for support_nf in _SUPPORT_NFS:
        nf_sandbox = sandbox(support_nf)
        await nf_sandbox.exec(
            ["sh", "-c", "pkill -f open5gs- 2>/dev/null || true"],
            timeout=5,
        )
    await asyncio.sleep(_SUPPORT_NF_RESTART_GRACE_S)
    logger.info("Support NFs restarted to connect to NRF")


async def wait_for_network_functions() -> None:
    """Wait for the network to boot in dependency order."""
    if not await _wait_for_nrf():
        raise DeploymentFailed("NRF did not start", stage="network_boot")

    await _restart_support_nfs()

    amf_ok, upf_ok, smf_ok = await asyncio.gather(
        _wait_for_amf(), _wait_for_upf(), _wait_for_smf(),
    )
    if not (amf_ok and upf_ok and smf_ok):
        raise DeploymentFailed(
            f"Core NFs not healthy: AMF={amf_ok} UPF={upf_ok} SMF={smf_ok}",
            stage="network_boot",
        )

    if not await _wait_for_gnb():
        raise DeploymentFailed("gNB did not start", stage="network_boot")

    if not await _wait_for_ue():
        raise DeploymentFailed(
            f"UE PDU session not established within {NF_HEALTH_TIMEOUT_S:.0f}s",
            stage="pdu_session_gate",
        )


async def deploy_and_measure(state: TaskState) -> None:
    """Write configs, boot the network, and capture one live KPI pass."""
    submission = state.store_as(EndToEndSubmission)
    configs = collect_compiled_configs(
        submission.nrf_config,
        submission.amf_config,
        submission.smf_config,
        submission.upf_config,
        submission.gnb_config,
        submission.ue_config,
    )
    await write_component_configs(configs)
    await provision_subscriber(submission.subscriber_config or {})
    await configure_upf_dataplane(submission.upf_config or {})
    await wait_for_network_functions()
    try:
        submission.measurement = await measure_network()
    except MeasurementError as exc:
        raise DeploymentFailed(str(exc), stage="measurement") from exc
