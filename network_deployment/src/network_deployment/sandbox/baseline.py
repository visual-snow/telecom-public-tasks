"""Baseline calibration — measure Docker networking overhead before agent acts."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from statistics import mean as stat_mean

from inspect_ai.util import sandbox

from network_deployment.config import DEFAULT_PROBE_ATTEMPTS
from network_deployment.runtime.network import DeploymentFailed
from network_deployment.sandbox.ping import parse_ping

logger = logging.getLogger(__name__)

CONVERGENCE_TIMEOUT = 90
CONVERGENCE_POLL_INTERVAL = 2
_BASELINE_EXPECTED_ERRORS = (
    OSError,
    RuntimeError,
    TimeoutError,
    json.JSONDecodeError,
    TypeError,
    ValueError,
)


async def wait_for_pdu_session(
    ue_id: str = "ue",
    timeout: float = CONVERGENCE_TIMEOUT,
) -> str:
    """Poll until UE has an active PDU session (uesimtun0 interface up).

    Returns the assigned IP address.
    """
    ue = sandbox(ue_id)
    elapsed = 0.0
    while elapsed < timeout:
        result = await ue.exec(["ip", "addr", "show", "uesimtun0"], timeout=5)
        if result.success and "inet " in result.stdout:
            match = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", result.stdout)
            ip = match.group(1) if match else "unknown"
            logger.info(f"PDU session active on {ue_id}: {ip}")
            return ip

        await asyncio.sleep(CONVERGENCE_POLL_INTERVAL)
        elapsed += CONVERGENCE_POLL_INTERVAL

    raise TimeoutError(
        f"UE '{ue_id}' did not establish PDU session within {timeout}s"
    )


async def measure_ping_rtt(
    ue_id: str = "ue",
    count: int = 20,
    target: str = "iperf3-server",
) -> float:
    """Run ping and return median RTT in milliseconds."""
    ue = sandbox(ue_id)
    result = await ue.exec(
        ["ping", "-c", str(count), "-i", "0.2", "-I", "uesimtun0", target],
        timeout=count + 30,
    )
    if not result.success:
        raise RuntimeError(f"Ping failed: {result.stderr or result.stdout}")

    stats = parse_ping(result.stdout)
    if not stats.rtts:
        raise RuntimeError(
            f"No RTT values parsed from ping output: {result.stdout[:500]}"
        )
    return stats.median_ms


async def measure_iperf3_throughput(
    ue_id: str = "ue",
    duration: int = 5,
    direction: str = "downlink",
    attempts: int = DEFAULT_PROBE_ATTEMPTS,
) -> float:
    """Run iperf3 and return throughput in Mbps."""
    ue = sandbox(ue_id)
    mbps_samples: list[float] = []
    errors: list[str] = []
    for attempt in range(1, attempts + 1):
        cmd = [
            "iperf3", "-c", "iperf3-server",
            "-t", str(duration),
            "-J",
            "--bind-dev", "uesimtun0",
        ]
        if direction == "downlink":
            cmd.append("-R")

        try:
            result = await ue.exec(cmd, timeout=duration + 30)
        except _BASELINE_EXPECTED_ERRORS as exc:
            errors.append(f"attempt {attempt}: {exc}")
            continue
        if not result.success:
            errors.append(
                f"attempt {attempt}: {result.stderr or result.stdout or 'iperf3 failed'}"
            )
            continue

        try:
            data = json.loads(result.stdout or "{}")
            end = data.get("end", {})
            sum_key = "sum_received" if direction == "downlink" else "sum_sent"
            bps = end.get(sum_key, {}).get("bits_per_second", 0)
            mbps_samples.append(float(bps) / 1_000_000)
        except (json.JSONDecodeError, TypeError, ValueError, AttributeError) as exc:
            errors.append(f"attempt {attempt}: failed to parse iperf3 JSON: {exc}")

    if mbps_samples:
        return stat_mean(mbps_samples)
    raise RuntimeError("; ".join(errors) or "iperf3 failed")


@dataclass
class BaselineResult:
    """Container for baseline KPI measurements."""

    latency_ms: float
    uplink_mbps: float
    downlink_mbps: float


def _baseline_category(stage: str, exc: BaseException) -> str:
    if isinstance(exc, TimeoutError):
        if stage == "pdu_session_gate":
            return "pdu_timeout"
        if "ping" in stage:
            return "ping_timeout"
        if "iperf" in stage:
            return "iperf_timeout"
        return "probe_timeout"
    if "parse" in str(exc).lower():
        return "iperf_parse_failed" if "iperf" in stage else "ping_parse_failed"
    if "iperf" in stage:
        return "iperf_failed"
    if "ping" in stage:
        return "ping_failed"
    return "probe_failed"


def _raise_baseline_failure(message: str, stage: str, exc: BaseException) -> None:
    raise DeploymentFailed.from_exception(
        message,
        exc,
        stage=stage,
        category=_baseline_category(stage, exc),
    ) from exc


async def measure_baseline(
    ue_id: str = "ue",
    *,
    pdu_already_verified: bool = False,
) -> BaselineResult:
    """Run full baseline calibration: latency + UL/DL throughput."""
    if not pdu_already_verified:
        try:
            await wait_for_pdu_session(ue_id)
        except _BASELINE_EXPECTED_ERRORS as exc:
            _raise_baseline_failure(
                "PDU session gate failed",
                "pdu_session_gate",
                exc,
            )

    try:
        latency = await measure_ping_rtt(ue_id, count=20)
    except _BASELINE_EXPECTED_ERRORS as exc:
        _raise_baseline_failure("baseline ping failed", "baseline_ping", exc)

    try:
        dl = await measure_iperf3_throughput(ue_id, duration=5, direction="downlink")
    except _BASELINE_EXPECTED_ERRORS as exc:
        _raise_baseline_failure(
            "baseline downlink iperf failed",
            "baseline_iperf_downlink",
            exc,
        )

    try:
        ul = await measure_iperf3_throughput(ue_id, duration=5, direction="uplink")
    except _BASELINE_EXPECTED_ERRORS as exc:
        _raise_baseline_failure(
            "baseline uplink iperf failed",
            "baseline_iperf_uplink",
            exc,
        )

    logger.info(
        f"Baseline: latency={latency:.2f}ms, UL={ul:.2f}Mbps, DL={dl:.2f}Mbps"
    )
    return BaselineResult(latency_ms=latency, uplink_mbps=ul, downlink_mbps=dl)
