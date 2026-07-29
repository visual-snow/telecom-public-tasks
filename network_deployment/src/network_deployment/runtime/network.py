"""Open5GS lifecycle: write configs, provision subscriber, wait for NF health."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from typing import Any

from inspect_ai.util import sandbox

from network_deployment.config import (
    NF_HEALTH_POLL_S,
    NF_HEALTH_TIMEOUT_S,
    UPF_OGSTUN_WAIT_S,
)
from network_deployment.sandbox.state import mbps_to_unit
from network_deployment.tools.compiler import (
    compile_amf,
    compile_gnb,
    compile_nrf,
    compile_smf,
    compile_ue,
    compile_upf,
)

logger = logging.getLogger(__name__)

_EXPECTED_DEPLOY_ERRORS = (OSError, RuntimeError, TimeoutError)
_REQUIRED_NFS = ("nrf", "amf", "smf", "upf", "gnb", "ue")
_SUPPORT_NFS = ("ausf", "udm", "udr", "pcf", "bsf", "nssf")
_SUPPORT_NF_RESTART_GRACE_S = 5.0


class DeploymentFailed(RuntimeError):
    """Expected sandbox failure that should zero-score the run."""

    def __init__(
        self,
        message: str,
        *,
        stage: str | None = None,
        category: str | None = None,
        detail: str | None = None,
        exception_type: str | None = None,
    ) -> None:
        super().__init__(message)
        self.stage = stage
        self.category = category
        self.detail = detail
        self.exception_type = exception_type

    @classmethod
    def from_exception(
        cls,
        message: str,
        exc: BaseException,
        *,
        stage: str,
        category: str,
    ) -> "DeploymentFailed":
        return cls(
            message,
            stage=stage,
            category=category,
            detail=str(exc) or exc.__class__.__name__,
            exception_type=exc.__class__.__name__,
        )


@dataclass(frozen=True, slots=True)
class NfHealth:
    """Health verdict after the NF wait sequence."""

    ok: bool
    failure_reason: str | None = None
    failure_stage: str | None = None
    failure_category: str | None = None
    failure_detail: str | None = None
    failure_exception_type: str | None = None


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

    ul_val, ul_unit = mbps_to_unit(config.get("ambr_ul_mbps", 1.0))
    dl_val, dl_unit = mbps_to_unit(config.get("ambr_dl_mbps", 1.0))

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
            v, u = mbps_to_unit(config["gbr_ul_mbps"])
            gbr["uplink"] = {"value": v, "unit": u}
        if config.get("gbr_dl_mbps") is not None:
            v, u = mbps_to_unit(config["gbr_dl_mbps"])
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
    net_addr, prefix = subnet.split("/")
    octets = net_addr.split(".")
    gateway_ip = f"{octets[0]}.{octets[1]}.{octets[2]}.1/{prefix}"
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
                category="sandbox_write_failed",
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
            category="mongo_exec_failed",
        ) from exc
    if not result.success:
        logger.error("Subscriber provisioning failed: %s", result.stderr)
        return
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
            category="ogstun_timeout",
            detail=f"ogstun missing after {UPF_OGSTUN_WAIT_S}s",
            exception_type="TimeoutError",
        )
    setup_cmd = derive_upf_dataplane_command(upf_config)
    try:
        result = await upf.exec(["sh", "-c", setup_cmd], timeout=10)
    except _EXPECTED_DEPLOY_ERRORS as exc:
        raise DeploymentFailed.from_exception(
            "failed to configure UPF ogstun interface",
            exc,
            stage="upf_dataplane",
            category="ogstun_setup_failed",
        ) from exc
    if not result.success:
        raise DeploymentFailed(
            f"UPF ogstun setup failed: {result.stderr}",
            stage="upf_dataplane",
            category="ogstun_setup_failed",
            detail=result.stderr or result.stdout or "UPF setup command failed",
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
    """Wait for the gNB's NGAP association to the AMF, not just its process.

    UERANSIM makes one SCTP attempt to the AMF at startup and does not retry.
    If the AMF is not yet listening the attempt is refused, the gNB keeps
    running with a barred cell, and `pgrep` reports it healthy. The UE is then
    started, finds only a barred cell, and the deploy fails 120s later with
    "UE PDU session not established" and nothing pointing at the cause.

    An established association is the functional check, matching what the other
    NFs here do: the AMF checks its SCTP endpoint, the UPF its tunnel device,
    the SMF its PFCP port.
    """
    return await _wait_for_nf(
        "gnb",
        # 38412 is the AMF's NGAP port; an entry here means the association is
        # established, not merely attempted. Counting associations instead would
        # also pass on an unrelated one.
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


async def wait_for_network_functions() -> NfHealth:
    """Boot the NFs in dependency order. Returns the verdict.

    UE PDU session establishment is a named gate. Without uesimtun0,
    later baseline probes cannot produce meaningful KPI evidence.
    """
    if not await _wait_for_nrf():
        return NfHealth(
            ok=False,
            failure_reason="NRF did not start",
            failure_stage="network_boot",
            failure_category="nf_health_failed",
            failure_detail="NRF health check did not pass",
        )

    await _restart_support_nfs()

    amf_ok, upf_ok, smf_ok = await asyncio.gather(
        _wait_for_amf(), _wait_for_upf(), _wait_for_smf(),
    )
    if not (amf_ok and upf_ok and smf_ok):
        reason = f"Core NFs not healthy: AMF={amf_ok} UPF={upf_ok} SMF={smf_ok}"
        return NfHealth(
            ok=False,
            failure_reason=reason,
            failure_stage="network_boot",
            failure_category="nf_health_failed",
            failure_detail=reason,
        )

    if not await _wait_for_gnb():
        return NfHealth(
            ok=False,
            failure_reason="gNB did not start",
            failure_stage="network_boot",
            failure_category="nf_health_failed",
            failure_detail="gNB process health check did not pass",
        )

    if not await _wait_for_ue():
        reason = f"UE PDU session not established within {NF_HEALTH_TIMEOUT_S:.0f}s"
        return NfHealth(
            ok=False,
            failure_reason=reason,
            failure_stage="pdu_session_gate",
            failure_category="pdu_timeout",
            failure_detail='uesimtun0 with IPv4 address did not appear on UE',
            failure_exception_type="TimeoutError",
        )

    return NfHealth(ok=True)
