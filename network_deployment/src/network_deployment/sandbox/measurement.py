"""Official KPI measurement suite — runs after agent finalizes configuration.

Supports repeated sampling with reliability metrics (CoV, pass ratio),
jitter/loss extraction, and anti-spoofing target validation.
Adapted from 5gs-sandbox network connectivity scoring helpers.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from ipaddress import ip_address
from statistics import mean as stat_mean
from statistics import pstdev
from typing import Any

from inspect_ai.util import sandbox

from network_deployment.config import DEFAULT_PROBE_ATTEMPTS, MIN_PASS_RATIO
from network_deployment.runtime.network import DeploymentFailed
from network_deployment.sandbox.baseline import (
    BaselineResult,
    wait_for_pdu_session,
)
from network_deployment.sandbox.ping import parse_ping

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Repeated sampling infrastructure
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class RepeatedSampleResult:
    """Summary for repeated network measurements."""

    attempts: int
    successes: int
    pass_count: int
    pass_ratio: float
    mean_value: float
    coefficient_of_variation: float
    samples: list[float]
    metadata: dict[str, Any]


def _coefficient_of_variation(samples: list[float], mean_value: float) -> float:
    if len(samples) < 2 or mean_value <= 0:
        return 0.0
    return pstdev(samples) / mean_value


def _build_summary(
    *,
    attempts: int,
    successes: int,
    pass_count: int,
    samples: list[float],
    metadata: dict[str, Any],
) -> RepeatedSampleResult:
    mean_value = stat_mean(samples) if samples else 0.0
    pass_ratio = pass_count / attempts if attempts else 0.0
    return RepeatedSampleResult(
        attempts=attempts,
        successes=successes,
        pass_count=pass_count,
        pass_ratio=pass_ratio,
        mean_value=mean_value,
        coefficient_of_variation=_coefficient_of_variation(samples, mean_value),
        samples=samples,
        metadata=metadata,
    )


# ---------------------------------------------------------------------------
# Anti-spoofing target validation
# ---------------------------------------------------------------------------


async def _collect_local_addresses(ue_id: str) -> tuple[set[str], str | None]:
    """Collect UE-local IP addresses from all interfaces."""
    try:
        result = await sandbox(ue_id).exec(["ip", "-j", "addr", "show"], timeout=15)
    except Exception as exc:
        return set(), f"failed to inspect UE addresses: {exc}"

    if not result.success:
        return set(), f"failed to inspect UE addresses: {result.stderr or result.stdout}"

    try:
        payload = json.loads(result.stdout or "[]")
    except json.JSONDecodeError as exc:
        return set(), f"failed to parse UE addresses: {exc}"

    local_ips: set[str] = set()
    if not isinstance(payload, list):
        return local_ips, "unexpected ip -j addr show output"

    for iface in payload:
        if not isinstance(iface, dict):
            continue
        addr_info = iface.get("addr_info", [])
        if not isinstance(addr_info, list):
            continue
        for addr in addr_info:
            if not isinstance(addr, dict):
                continue
            local = addr.get("local")
            if isinstance(local, str) and local:
                local_ips.add(local)
    return local_ips, None


async def _resolve_target_ips(target: str, ue_id: str) -> tuple[set[str], str | None]:
    """Resolve a target hostname from inside UE sandbox."""
    try:
        return {str(ip_address(target))}, None
    except ValueError:
        pass

    resolved_ips: set[str] = set()
    for cmd in (["getent", "ahosts", target], ["getent", "hosts", target]):
        try:
            result = await sandbox(ue_id).exec(cmd, timeout=10)
        except Exception:
            continue
        if not result.success or not (result.stdout or "").strip():
            continue
        for line in (result.stdout or "").splitlines():
            first_token = line.split(maxsplit=1)[0] if line.strip() else ""
            try:
                resolved_ips.add(str(ip_address(first_token)))
            except ValueError:
                continue
        if resolved_ips:
            return resolved_ips, None

    try:
        probe = await sandbox(ue_id).exec(
            ["ping", "-c", "1", "-W", "1", "-I", "uesimtun0", target],
            timeout=8,
        )
    except Exception as exc:
        return set(), f"failed to resolve {target}: {exc}"

    probe_text = f"{probe.stdout or ''}\n{probe.stderr or ''}"
    for candidate in re.findall(r"\(([^)]+)\)", probe_text):
        try:
            resolved_ips.add(str(ip_address(candidate.strip())))
        except ValueError:
            continue

    if resolved_ips:
        return resolved_ips, None
    return set(), f"failed to resolve {target}"


async def validate_non_local_target(
    target: str,
    ue_id: str,
) -> tuple[bool, str, dict[str, Any]]:
    """Reject targets that resolve to loopback or UE-local interface addresses."""
    local_ips, local_err = await _collect_local_addresses(ue_id)
    if local_err:
        return False, f"Target guard failed: {local_err}", {}

    resolved_ips, resolve_err = await _resolve_target_ips(target, ue_id)
    metadata: dict[str, Any] = {
        "target": target,
        "resolved_ips": sorted(resolved_ips),
        "local_ips": sorted(local_ips),
    }
    if resolve_err:
        return False, f"Target guard failed: {resolve_err}", metadata

    spoofed_ips = [
        ip for ip in sorted(resolved_ips)
        if ip in local_ips or ip_address(ip).is_loopback
    ]
    metadata["spoofed_ips"] = spoofed_ips
    if spoofed_ips:
        return (
            False,
            f"Target spoof detected: {target} resolves to UE-local IP(s): "
            f"{', '.join(spoofed_ips)}",
            metadata,
        )

    return True, "", metadata


# ---------------------------------------------------------------------------
# Repeated sampling
# ---------------------------------------------------------------------------


async def _run_ping_samples(
    *,
    target: str,
    ue_id: str,
    count: int,
    attempts: int = DEFAULT_PROBE_ATTEMPTS,
) -> RepeatedSampleResult:
    """Run ping repeatedly and summarize RTT reliability."""
    per_attempt: list[dict[str, Any]] = []
    rtt_samples: list[float] = []
    jitter_samples: list[float] = []
    loss_samples: list[float] = []
    successes = 0

    for attempt_num in range(1, attempts + 1):
        try:
            result = await sandbox(ue_id).exec(
                ["ping", "-c", str(count), "-i", "0.2", "-I", "uesimtun0", target],
                timeout=count + 30,
            )
        except Exception as exc:
            per_attempt.append({"attempt": attempt_num, "ok": False, "error": str(exc)})
            continue

        if not result.success:
            per_attempt.append({
                "attempt": attempt_num,
                "ok": False,
                "error": result.stderr or result.stdout or "no response",
            })
            continue

        stats = parse_ping(result.stdout or "")
        avg_ms = stats.avg_ms if stats.avg_ms > 0 else None
        jitter_ms = stats.mdev_ms if stats.avg_ms > 0 else None
        loss_pct = stats.packet_loss_pct
        if avg_ms is None:
            per_attempt.append(
                {"attempt": attempt_num, "ok": False, "error": "could not parse RTT stats"}
            )
            continue

        successes += 1
        rtt_samples.append(avg_ms)
        if jitter_ms is not None:
            jitter_samples.append(jitter_ms)
        loss_samples.append(loss_pct)
        per_attempt.append({
            "attempt": attempt_num,
            "ok": True,
            "avg_ms": avg_ms,
            "jitter_ms": jitter_ms,
            "loss_pct": loss_pct,
        })

    metadata: dict[str, Any] = {
        "target": target,
        "count": count,
        "attempts": per_attempt,
        "jitter_mean_ms": stat_mean(jitter_samples) if jitter_samples else 999.0,
        "loss_mean_pct": stat_mean(loss_samples) if loss_samples else 100.0,
    }
    return _build_summary(
        attempts=attempts,
        successes=successes,
        pass_count=successes,
        samples=rtt_samples,
        metadata=metadata,
    )


async def _run_iperf_samples(
    *,
    direction: str,
    target: str,
    ue_id: str,
    duration: int = 10,
    attempts: int = DEFAULT_PROBE_ATTEMPTS,
) -> RepeatedSampleResult:
    """Run iperf3 repeatedly and summarize throughput reliability."""
    per_attempt: list[dict[str, Any]] = []
    mbps_samples: list[float] = []
    successes = 0

    for attempt_num in range(1, attempts + 1):
        cmd = [
            "iperf3", "-c", target,
            "-t", str(duration),
            "-J",
            "--bind-dev", "uesimtun0",
        ]
        if direction == "downlink":
            cmd.append("-R")

        try:
            result = await sandbox(ue_id).exec(cmd, timeout=duration + 30)
        except Exception as exc:
            per_attempt.append({"attempt": attempt_num, "ok": False, "error": str(exc)})
            continue

        if not result.success:
            per_attempt.append({
                "attempt": attempt_num,
                "ok": False,
                "error": result.stderr or result.stdout or "iperf3 failed",
            })
            continue

        try:
            data = json.loads(result.stdout or "{}")
            end = data.get("end", {})
            sum_key = "sum_received" if direction == "downlink" else "sum_sent"
            bps = end.get(sum_key, {}).get("bits_per_second", 0)
            mbps = float(bps) / 1_000_000
        except (json.JSONDecodeError, TypeError, ValueError, AttributeError):
            per_attempt.append({
                "attempt": attempt_num,
                "ok": False,
                "error": "failed to parse iperf3 JSON output",
            })
            continue

        successes += 1
        mbps_samples.append(mbps)
        per_attempt.append({
            "attempt": attempt_num,
            "ok": True,
            "mbps": mbps,
        })

    return _build_summary(
        attempts=attempts,
        successes=successes,
        pass_count=successes,
        samples=mbps_samples,
        metadata={
            "direction": direction,
            "target": target,
            "duration_s": duration,
            "attempts": per_attempt,
        },
    )


# ---------------------------------------------------------------------------
# Structural checks
# ---------------------------------------------------------------------------


async def check_ue_registered(ue_id: str = "ue") -> tuple[bool, str]:
    """Check if UE has registered (uesimtun0 interface with IP)."""
    try:
        result = await sandbox(ue_id).exec(
            ["ip", "addr", "show", "uesimtun0"], timeout=5,
        )
    except Exception as e:
        return False, f"Error reaching {ue_id}: {e}"

    if not result.success:
        return False, f"uesimtun0 not found on {ue_id} — UE not registered"

    ip_match = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", result.stdout)
    if ip_match:
        return True, f"UE registered with IP {ip_match.group(1)}"
    return False, f"uesimtun0 exists on {ue_id} but no IP assigned"


async def check_connectivity(
    target: str = "iperf3-server",
    ue_id: str = "ue",
    count: int = 3,
) -> tuple[bool, str]:
    """Check if UE can ping a target through the 5G data plane."""
    target_ok, target_detail, _ = await validate_non_local_target(target, ue_id)
    if not target_ok:
        return False, target_detail

    summary = await _run_ping_samples(
        target=target, ue_id=ue_id, count=count, attempts=3,
    )
    if summary.successes > 0 and summary.pass_ratio >= MIN_PASS_RATIO:
        return (
            True,
            f"Ping {target} OK (avg {summary.mean_value:.2f}ms, "
            f"cv {summary.coefficient_of_variation:.2f}, "
            f"pass_ratio {summary.pass_ratio:.2f})",
        )
    return (
        False,
        f"Ping {target} failed (pass_ratio {summary.pass_ratio:.2f})",
    )


# ---------------------------------------------------------------------------
# Measurement result
# ---------------------------------------------------------------------------


@dataclass
class MeasurementResult:
    """Normalized KPI measurements with reliability metrics for scoring."""

    # Core KPIs
    latency_ms: float
    uplink_mbps: float
    downlink_mbps: float
    raw_latency_ms: float
    raw_uplink_mbps: float
    raw_downlink_mbps: float

    # Extended KPIs
    jitter_ms: float = 0.0
    packet_loss_pct: float = 0.0

    # Reliability metrics (from repeated sampling)
    latency_pass_ratio: float = 1.0
    uplink_pass_ratio: float = 1.0
    downlink_pass_ratio: float = 1.0
    latency_cov: float = 0.0
    uplink_cov: float = 0.0
    downlink_cov: float = 0.0
    latency_samples_ms: list[float] = field(default_factory=list)
    uplink_samples_mbps: list[float] = field(default_factory=list)
    downlink_samples_mbps: list[float] = field(default_factory=list)
    latency_attempts: list[dict[str, Any]] = field(default_factory=list)
    uplink_attempts: list[dict[str, Any]] = field(default_factory=list)
    downlink_attempts: list[dict[str, Any]] = field(default_factory=list)

    # Structural checks
    ue_registered: bool = False
    connectivity_ok: bool = False
    target_valid: bool = True


async def measure_official(
    baseline: BaselineResult,
    ue_id: str = "ue",
    target: str = "iperf3-server",
    attempts: int = DEFAULT_PROBE_ATTEMPTS,
) -> MeasurementResult:
    """Take official KPI measurements with repeated sampling and reliability metrics.

    Latency is normalized by subtracting baseline (Docker overhead).
    Throughput is kept raw (bottleneck-governed by AMBR/tc limits).
    """
    try:
        await wait_for_pdu_session(ue_id, timeout=90)
    except (OSError, RuntimeError, TimeoutError) as exc:
        raise DeploymentFailed.from_exception(
            "official PDU session gate failed",
            exc,
            stage="official_pdu_gate",
            category="pdu_timeout",
        ) from exc

    # Anti-spoofing target validation
    target_ok, target_detail, _ = await validate_non_local_target(target, ue_id)
    if not target_ok:
        logger.warning(f"Target validation failed: {target_detail}")
        return MeasurementResult(
            latency_ms=999.0, uplink_mbps=0.0, downlink_mbps=0.0,
            raw_latency_ms=999.0, raw_uplink_mbps=0.0, raw_downlink_mbps=0.0,
            jitter_ms=999.0, packet_loss_pct=100.0,
            latency_pass_ratio=0.0, uplink_pass_ratio=0.0, downlink_pass_ratio=0.0,
            ue_registered=False, connectivity_ok=False, target_valid=False,
        )

    # Structural checks
    ue_reg, ue_detail = await check_ue_registered(ue_id)
    conn_ok, conn_detail = await check_connectivity(target, ue_id)
    logger.info(
        f"Structural: UE registered={ue_reg} ({ue_detail}), "
        f"connectivity={conn_ok} ({conn_detail})"
    )

    # Repeated ping sampling → latency, jitter, packet loss
    ping_result = await _run_ping_samples(
        target=target, ue_id=ue_id, count=30, attempts=attempts,
    )
    raw_latency = ping_result.mean_value if ping_result.successes > 0 else 999.0
    jitter = ping_result.metadata.get("jitter_mean_ms", 999.0)
    loss = ping_result.metadata.get("loss_mean_pct", 100.0)

    # Repeated iperf3 sampling → downlink
    dl_result = await _run_iperf_samples(
        direction="downlink", target=target, ue_id=ue_id,
        duration=10, attempts=attempts,
    )
    raw_dl = dl_result.mean_value if dl_result.successes > 0 else 0.0

    # Repeated iperf3 sampling → uplink
    ul_result = await _run_iperf_samples(
        direction="uplink", target=target, ue_id=ue_id,
        duration=10, attempts=attempts,
    )
    raw_ul = ul_result.mean_value if ul_result.successes > 0 else 0.0

    # Normalize latency by subtracting Docker overhead
    normalized_latency = max(0.0, raw_latency - baseline.latency_ms)

    logger.info(
        f"Official: raw_latency={raw_latency:.2f}ms "
        f"(baseline={baseline.latency_ms:.2f}ms, normalized={normalized_latency:.2f}ms), "
        f"UL={raw_ul:.2f}Mbps, DL={raw_dl:.2f}Mbps, "
        f"jitter={jitter:.2f}ms, loss={loss:.1f}%"
    )
    logger.info(
        f"Reliability: latency(cv={ping_result.coefficient_of_variation:.2f}, "
        f"pr={ping_result.pass_ratio:.2f}), "
        f"UL(cv={ul_result.coefficient_of_variation:.2f}, "
        f"pr={ul_result.pass_ratio:.2f}), "
        f"DL(cv={dl_result.coefficient_of_variation:.2f}, "
        f"pr={dl_result.pass_ratio:.2f})"
    )

    return MeasurementResult(
        latency_ms=normalized_latency,
        uplink_mbps=raw_ul,
        downlink_mbps=raw_dl,
        raw_latency_ms=raw_latency,
        raw_uplink_mbps=raw_ul,
        raw_downlink_mbps=raw_dl,
        jitter_ms=jitter,
        packet_loss_pct=loss,
        latency_pass_ratio=ping_result.pass_ratio,
        uplink_pass_ratio=ul_result.pass_ratio,
        downlink_pass_ratio=dl_result.pass_ratio,
        latency_cov=ping_result.coefficient_of_variation,
        uplink_cov=ul_result.coefficient_of_variation,
        downlink_cov=dl_result.coefficient_of_variation,
        latency_samples_ms=list(ping_result.samples),
        uplink_samples_mbps=list(ul_result.samples),
        downlink_samples_mbps=list(dl_result.samples),
        latency_attempts=list(ping_result.metadata.get("attempts", [])),
        uplink_attempts=list(ul_result.metadata.get("attempts", [])),
        downlink_attempts=list(dl_result.metadata.get("attempts", [])),
        ue_registered=ue_reg,
        connectivity_ok=conn_ok,
        target_valid=True,
    )
