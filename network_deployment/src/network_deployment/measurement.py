"""Live latency and throughput probes through the UE tunnel."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from statistics import fmean, pstdev

from inspect_ai.util import sandbox

from network_deployment.config import DEFAULT_PROBE_ATTEMPTS
from network_deployment.state import Measurement

TARGET = "iperf3-server"
UE = "ue"


class MeasurementError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Samples:
    values: list[float]
    attempts: int

    @property
    def mean(self) -> float:
        return fmean(self.values)

    @property
    def pass_ratio(self) -> float:
        return len(self.values) / self.attempts

    @property
    def coefficient_of_variation(self) -> float:
        return pstdev(self.values) / self.mean if len(self.values) > 1 and self.mean else 0.0


async def _ping(attempts: int) -> tuple[Samples, float, float]:
    latencies: list[float] = []
    jitters: list[float] = []
    losses: list[float] = []
    ue = sandbox(UE)

    for _ in range(attempts):
        try:
            result = await ue.exec(
                ["ping", "-q", "-c", "30", "-i", "0.2", "-I", "uesimtun0", TARGET],
                timeout=40,
            )
        except (OSError, RuntimeError, TimeoutError):
            continue

        summary = re.search(
            r"(?:rtt|round-trip) min/avg/max/(?:mdev|stddev) = "
            r"[\d.]+/([\d.]+)/[\d.]+/([\d.]+)",
            result.stdout,
        )
        loss = re.search(r"([\d.]+)% packet loss", result.stdout)
        if summary and loss:
            latencies.append(float(summary.group(1)))
            jitters.append(float(summary.group(2)))
            losses.append(float(loss.group(1)))

    if not latencies:
        raise MeasurementError("ping produced no measurements")
    return Samples(latencies, attempts), fmean(jitters), fmean(losses)


async def _iperf(direction: str, attempts: int) -> Samples:
    throughputs: list[float] = []
    ue = sandbox(UE)

    for _ in range(attempts):
        command = [
            "iperf3",
            "-c",
            TARGET,
            "-t",
            "10",
            "--json",
            "--bind-dev",
            "uesimtun0",
        ]
        if direction == "downlink":
            command.append("--reverse")
        try:
            result = await ue.exec(command, timeout=40)
            summary = json.loads(result.stdout)["end"]
            key = "sum_received" if direction == "downlink" else "sum_sent"
            throughputs.append(float(summary[key]["bits_per_second"]) / 1_000_000)
        except (OSError, RuntimeError, TimeoutError, KeyError, TypeError, ValueError):
            continue

    if not throughputs:
        raise MeasurementError(f"{direction} iperf3 produced no measurements")
    return Samples(throughputs, attempts)


async def measure_network(attempts: int = DEFAULT_PROBE_ATTEMPTS) -> Measurement:
    """Measure the configured network once, with repeated probes for stability."""
    latency, jitter, loss = await _ping(attempts)
    downlink = await _iperf("downlink", attempts)
    uplink = await _iperf("uplink", attempts)
    return Measurement(
        latency_ms=latency.mean,
        uplink_mbps=uplink.mean,
        downlink_mbps=downlink.mean,
        jitter_ms=jitter,
        packet_loss_pct=loss,
        latency_pass_ratio=latency.pass_ratio,
        uplink_pass_ratio=uplink.pass_ratio,
        downlink_pass_ratio=downlink.pass_ratio,
        latency_cov=latency.coefficient_of_variation,
        uplink_cov=uplink.coefficient_of_variation,
        downlink_cov=downlink.coefficient_of_variation,
        latency_samples_ms=latency.values,
        uplink_samples_mbps=uplink.values,
        downlink_samples_mbps=downlink.values,
    )
