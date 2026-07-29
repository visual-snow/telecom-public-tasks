"""Shared ping output parser."""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field


@dataclass
class PingStats:
    min_ms: float = 0.0
    avg_ms: float = 0.0
    max_ms: float = 0.0
    mdev_ms: float = 0.0
    rtts: list[float] = field(default_factory=list)
    packet_loss_pct: float = 100.0

    @property
    def median_ms(self) -> float:
        if not self.rtts:
            return 0.0
        s = sorted(self.rtts)
        mid = len(s) // 2
        return s[mid] if len(s) % 2 else (s[mid - 1] + s[mid]) / 2

    @property
    def stddev_ms(self) -> float:
        if len(self.rtts) < 2:
            return 0.0
        return statistics.pstdev(self.rtts)


def parse_ping(output: str) -> PingStats:
    result = PingStats()
    result.rtts = [float(m) for m in re.findall(r"time=([\d.]+)\s*ms", output)]

    loss_match = re.search(r"([\d.]+)% packet loss", output)
    if loss_match:
        result.packet_loss_pct = float(loss_match.group(1))

    rtt_match = re.search(
        r"(?:rtt|round-trip) min/avg/max/(?:mdev|stddev) = "
        r"([\d.]+)/([\d.]+)/([\d.]+)/([\d.]+)",
        output,
    )
    if rtt_match:
        result.min_ms = float(rtt_match.group(1))
        result.avg_ms = float(rtt_match.group(2))
        result.max_ms = float(rtt_match.group(3))
        result.mdev_ms = float(rtt_match.group(4))

    return result
