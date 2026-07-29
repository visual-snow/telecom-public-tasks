"""Link shaping: backhaul impairments and per-flow QoS simulation."""

from __future__ import annotations

import logging

from inspect_ai.util import sandbox

from network_deployment.config import BACKHAUL_RATE_MBIT
from network_deployment.runtime.network import DeploymentFailed
from network_deployment.sandbox.qos_simulation import (
    SimulationResult,
    apply_qos_simulation,
)

logger = logging.getLogger(__name__)

_EXPECTED_DEPLOY_ERRORS = (OSError, RuntimeError, TimeoutError)

_BASELINE_TC_SCRIPT = (
    "set -eu\n"
    "modprobe ifb numifbs=1 >/dev/null 2>&1 || true\n"
    "ip link add ifb0 type ifb 2>/dev/null || true\n"
    "ip link set dev ifb0 up\n"
    "tc qdisc del dev ogstun root 2>/dev/null || true\n"
    "tc qdisc del dev ogstun ingress 2>/dev/null || true\n"
    "tc qdisc del dev ifb0 root 2>/dev/null || true\n"
    f"tc qdisc add dev ogstun root handle 1: tbf rate {BACKHAUL_RATE_MBIT}mbit "
    "burst 256kbit limit 100000\n"
    "tc qdisc add dev ogstun parent 1:1 handle 10: netem delay 0ms\n"
    "tc qdisc add dev ogstun handle ffff: ingress\n"
    "tc filter add dev ogstun parent ffff: protocol all u32 match u32 0 0 "
    "action mirred egress redirect dev ifb0\n"
    f"tc qdisc add dev ifb0 root handle 2: tbf rate {BACKHAUL_RATE_MBIT}mbit "
    "burst 256kbit limit 100000\n"
    "tc qdisc add dev ifb0 parent 2:1 handle 20: netem delay 0ms\n"
)


async def apply_baseline_impairments() -> None:
    """Apply a 0ms-netem token-bucket cap on the UPF — the backhaul placeholder."""
    upf = sandbox("upf")
    try:
        result = await upf.exec(["sh", "-c", _BASELINE_TC_SCRIPT], timeout=10)
    except _EXPECTED_DEPLOY_ERRORS as exc:
        raise DeploymentFailed.from_exception(
            "failed to set up base impairments",
            exc,
            stage="baseline_impairments",
            category="shape_failed",
        ) from exc
    if not result.success:
        raise DeploymentFailed(
            f"failed to set up base impairments: {result.stderr}",
            stage="baseline_impairments",
            category="shape_failed",
            detail=result.stderr or result.stdout or "tc setup failed",
        )
    logger.info("Base impairments applied (0ms netem, tbf only)")


async def apply_qos_shaping(subscriber_imsi: str | None) -> SimulationResult:
    """Read the subscriber QoS, compute the netem delay, apply it on the UPF."""
    try:
        if subscriber_imsi:
            return await apply_qos_simulation(subscriber_imsi)
        return await apply_qos_simulation()
    except _EXPECTED_DEPLOY_ERRORS as exc:
        raise DeploymentFailed.from_exception(
            "QoS simulation failed",
            exc,
            stage="qos_shaping",
            category="shape_failed",
        ) from exc
