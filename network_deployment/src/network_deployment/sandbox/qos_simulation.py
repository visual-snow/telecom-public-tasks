"""QoS simulation layer — maps 5QI + ARP + GBR to netem delay.

Three multiplicative factors grounded in 3GPP TS 23.501:
  effective_delay = (PDB / 4) × arp_factor × contention_factor

  - PDB / 4              — base delay from 5QI class (Table 5.7.4-1)
  - arp_factor (0.85–1.0) — scheduling priority benefit (§5.7.2.2)
  - contention_factor     — GBR reservation protection  (§5.7.2.1, §5.7.2.4)
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from typing import Any

from inspect_ai.util import sandbox

from network_deployment.config import (
    ARP_BENEFIT_MAX,
    DEFAULT_SIMULATION_DELAY_MS,
    FIVE_QI_TABLE,
    GBR_PROTECTED_COEFF,
    GBR_UNPROTECTED_COEFF,
    NON_GBR_COEFF,
    FiveQIEntry,
)

logger = logging.getLogger(__name__)

# ── Data models ───────────────────────────────────────────────────────────────


@dataclass
class QoSConfig:
    """QoS parameters read from the subscriber record in MongoDB."""

    five_qi: int | None = None
    arp_priority: int | None = None
    ambr_ul: float | None = None
    ambr_dl: float | None = None
    gbr_ul: float | None = None
    gbr_dl: float | None = None
    mbr_ul: float | None = None
    mbr_dl: float | None = None


@dataclass
class SimulationResult:
    """Outcome of applying a QoS-based netem simulation."""

    five_qi: int | None
    delay_ms: float
    is_gbr: bool
    pdb_ms: int | None
    description: str
    arp_priority: int | None
    has_gbr_rates: bool
    contention_level: float
    arp_factor: float
    contention_factor: float
    requested_ambr_ul_mbps: float | None = None
    requested_ambr_dl_mbps: float | None = None
    requested_gbr_ul_mbps: float | None = None
    requested_gbr_dl_mbps: float | None = None
    effective_shaping_ul_mbps: float | None = None
    effective_shaping_dl_mbps: float | None = None
    throughput_shaping_applied: bool = False
    throughput_shaping_policy: str | None = None


# ── Helpers ───────────────────────────────────────────────────────────────────


def _parse_rate_mbps(rate_doc: Any) -> float | None:
    """Convert Open5GS ``{value, unit}`` rate document to Mbps.

    Unit encoding: 0 = bps, 1 = Kbps, 2 = Mbps, 3 = Gbps.
    """
    if not isinstance(rate_doc, dict):
        return None
    value = rate_doc.get("value")
    unit = rate_doc.get("unit")
    if value is None or unit is None:
        return None
    try:
        value = float(value)
        unit = int(unit)
    except (ValueError, TypeError):
        return None
    multipliers = {0: 1e-6, 1: 1e-3, 2: 1.0, 3: 1000.0}
    mult = multipliers.get(unit)
    if mult is None:
        return None
    return value * mult


THROUGHPUT_SHAPING_POLICY = (
    "effective_rate=min(ambr,gbr) when positive GBR is configured, otherwise ambr; "
    "ogstun=downlink, ifb0=uplink"
)


def _is_positive_rate(rate_mbps: float | None) -> bool:
    return rate_mbps is not None and rate_mbps > 0


def _effective_shaping_rate(
    ambr_mbps: float | None,
    gbr_mbps: float | None,
) -> float | None:
    """Derive the tc shaping rate from requested AMBR and optional GBR."""
    if _is_positive_rate(gbr_mbps):
        if _is_positive_rate(ambr_mbps):
            return min(ambr_mbps, gbr_mbps)
        return gbr_mbps
    if _is_positive_rate(ambr_mbps):
        return ambr_mbps
    return None


def _format_tc_rate(rate_mbps: float) -> str:
    """Format Mbps rates for tc without noisy trailing decimals."""
    return f"{rate_mbps:g}mbit"


# ── Subscriber query ──────────────────────────────────────────────────────────


async def read_subscriber_qos(
    imsi: str,
    sandbox_name: str = "mongo",
) -> QoSConfig:
    """Read QoS parameters from the Open5GS subscriber document.

    Queries MongoDB via mongosh inside the *sandbox_name* container and
    returns the parsed :class:`QoSConfig`.  If the subscriber is not found
    every field is ``None``.
    """
    mongo = sandbox(sandbox_name)

    js = (
        f"JSON.stringify(db.subscribers.findOne("
        f"{{imsi: '{imsi}'}}, "
        f"{{'slice': 1, ambr: 1, _id: 0}}))"
    )
    result = await mongo.exec(
        ["mongosh", "open5gs", "--quiet", "--eval", js],
        timeout=10,
    )

    if not result.success or not result.stdout.strip():
        logger.warning("Could not read subscriber %s: %s", imsi, result.stderr)
        return QoSConfig()

    raw = result.stdout.strip()
    if raw in ("null", ""):
        logger.warning("Subscriber %s not found in MongoDB", imsi)
        return QoSConfig()

    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as exc:
        logger.warning("Failed to parse QoS JSON for %s: %s", imsi, exc)
        return QoSConfig()

    slices = doc.get("slice")
    if not slices or not isinstance(slices, list):
        logger.warning("No slice data for %s", imsi)
        return QoSConfig()
    sessions = slices[0].get("session")
    if not sessions or not isinstance(sessions, list):
        logger.warning("No session data for %s in slice: %s", imsi, list(slices[0].keys()))
        return QoSConfig()
    session = sessions[0]
    qos = session.get("qos", {})
    if not qos:
        logger.warning("No QoS data for %s", imsi)
        return QoSConfig()

    ambr = session.get("ambr") or doc.get("ambr") or {}
    gbr = qos.get("gbr") or {}
    mbr = qos.get("mbr") or {}
    return QoSConfig(
        five_qi=qos.get("index"),
        arp_priority=(qos.get("arp") or {}).get("priority_level"),
        ambr_ul=_parse_rate_mbps(ambr.get("uplink")),
        ambr_dl=_parse_rate_mbps(ambr.get("downlink")),
        gbr_ul=_parse_rate_mbps(gbr.get("uplink")),
        gbr_dl=_parse_rate_mbps(gbr.get("downlink")),
        mbr_ul=_parse_rate_mbps(mbr.get("uplink")),
        mbr_dl=_parse_rate_mbps(mbr.get("downlink")),
    )


# ── Delay computation ─────────────────────────────────────────────────────────


def _compute_arp_factor(arp_priority: int | None) -> float:
    """ARP scheduling benefit: priority 1 → 0.85, priority 15 → 1.0 (linear)."""
    if arp_priority is None or not (1 <= arp_priority <= 15):
        return 1.0
    return 1.0 - ARP_BENEFIT_MAX * (15 - arp_priority) / 14


def _compute_contention_factor(
    entry: FiveQIEntry,
    has_gbr_rates: bool,
    contention_level: float,
) -> float:
    """Contention degradation based on GBR reservation quality."""
    contention_level = max(0.0, min(1.0, contention_level))
    if contention_level == 0.0:
        return 1.0
    if entry.resource_type == "GBR" and has_gbr_rates:
        coeff = GBR_PROTECTED_COEFF
    elif entry.resource_type == "GBR":
        coeff = GBR_UNPROTECTED_COEFF
    else:
        coeff = NON_GBR_COEFF
    return 1.0 + coeff * contention_level


def compute_simulation_delay(
    qos: QoSConfig,
    contention_level: float = 0.0,
) -> float:
    """Derive a netem delay (ms) from the full QoS configuration.

    Three multiplicative factors on the base PDB/4 delay:
      effective_delay = (PDB / 4) × arp_factor × contention_factor

    Returns :data:`DEFAULT_SIMULATION_DELAY_MS` for unconfigured / unknown 5QI.
    """
    if qos.five_qi is None or qos.five_qi == 0:
        return DEFAULT_SIMULATION_DELAY_MS

    entry = FIVE_QI_TABLE.get(qos.five_qi)
    if entry is None:
        logger.warning(
            "5QI %d not in FIVE_QI_TABLE — using default %.0f ms",
            qos.five_qi,
            DEFAULT_SIMULATION_DELAY_MS,
        )
        return DEFAULT_SIMULATION_DELAY_MS

    base_delay = entry.pdb_ms / 4.0
    arp_factor = _compute_arp_factor(qos.arp_priority)
    has_gbr_rates = _is_positive_rate(qos.gbr_ul) or _is_positive_rate(qos.gbr_dl)
    contention_factor = _compute_contention_factor(
        entry, has_gbr_rates, contention_level,
    )
    return base_delay * arp_factor * contention_factor


# ── Simulation entry point ────────────────────────────────────────────────────


async def apply_qos_simulation(
    imsi: str = "999700000000001",
    contention_level: float = 0.0,
    sandbox_name: str = "mongo",
) -> SimulationResult:
    """Read the agent's configured QoS and apply a matching netem delay.

    This runs in the solver chain *after* the agent finalises — it is **not**
    exposed as an agent tool. Netem is applied to the downlink direction
    (ogstun) and throughput shaping is applied directionally using the
    existing ogstun/ifb0 qdisc hierarchy.
    """
    qos = await read_subscriber_qos(imsi, sandbox_name=sandbox_name)
    delay = compute_simulation_delay(qos, contention_level=contention_level)

    # Look up table entry for metadata
    entry = FIVE_QI_TABLE.get(qos.five_qi) if qos.five_qi else None
    is_gbr = entry.resource_type == "GBR" if entry else False
    pdb_ms = entry.pdb_ms if entry else None
    description = entry.description if entry else "No QoS configured"
    arp_factor = _compute_arp_factor(qos.arp_priority)
    has_gbr_rates = _is_positive_rate(qos.gbr_ul) or _is_positive_rate(qos.gbr_dl)
    contention_factor = _compute_contention_factor(
        entry, has_gbr_rates, contention_level,
    ) if entry else 1.0
    effective_ul = _effective_shaping_rate(qos.ambr_ul, qos.gbr_ul)
    effective_dl = _effective_shaping_rate(qos.ambr_dl, qos.gbr_dl)

    # Apply netem and directional tbf shaping on the hierarchy created by
    # _setup_base_impairments: ogstun root for downlink, ifb0 root for uplink.
    upf = sandbox("upf")
    tc_commands: list[str] = []
    if effective_dl is not None:
        tc_commands.append(
            "tc qdisc replace dev ogstun root handle 1: "
            f"tbf rate {_format_tc_rate(effective_dl)} burst 256kbit limit 100000"
        )
    tc_commands.append(
        f"tc qdisc replace dev ogstun parent 1:1 handle 10: "
        f"netem delay {delay:.3f}ms"
    )
    if effective_ul is not None:
        tc_commands.append(
            "tc qdisc replace dev ifb0 root handle 2: "
            f"tbf rate {_format_tc_rate(effective_ul)} burst 256kbit limit 100000"
        )
        tc_commands.append(
            "tc qdisc replace dev ifb0 parent 2:1 handle 20: netem delay 0ms"
        )
    tc_cmd = "set -eu\n" + "\n".join(tc_commands)

    tc_result = await upf.exec(["sh", "-c", tc_cmd], timeout=10)
    if not tc_result.success:
        logger.error(
            "tc qdisc replace FAILED for QoS simulation: %s", tc_result.stderr,
        )
        # Retry once — the parent qdisc may not be ready yet
        await asyncio.sleep(1)
        tc_result = await upf.exec(["sh", "-c", tc_cmd], timeout=10)
        if not tc_result.success:
            logger.error(
                "tc qdisc replace RETRY FAILED for QoS simulation: %s",
                tc_result.stderr,
            )
    throughput_shaping_applied = (
        tc_result.success and (effective_ul is not None or effective_dl is not None)
    )

    # Verify netem was actually applied by reading it back
    verify_result = await upf.exec(
        ["tc", "qdisc", "show", "dev", "ogstun"], timeout=5,
    )
    if verify_result.success:
        tc_output = verify_result.stdout.strip()
        logger.info("ogstun qdisc state after apply: %s", tc_output)
        # Parse actual netem delay from tc output (e.g. "delay 63.75ms" or "delay 63750us")
        netem_match = re.search(r"delay\s+([\d.]+)(ms|us|s)\b", tc_output)
        if netem_match and delay > 0:
            val, unit = float(netem_match.group(1)), netem_match.group(2)
            actual_ms = val if unit == "ms" else val / 1000 if unit == "us" else val * 1000
            if abs(actual_ms - delay) > 1.0:
                logger.warning(
                    "netem delay mismatch: expected %.3fms, got %.3fms — "
                    "latency may be incorrect",
                    delay, actual_ms,
                )
            else:
                logger.info("netem delay confirmed: %.3fms", actual_ms)
        elif delay > 0 and "netem" not in tc_output:
            logger.warning(
                "netem qdisc not found in ogstun output — "
                "latency may read as 0.0. Output: %s",
                tc_output,
            )
    else:
        logger.warning(
            "Could not verify ogstun qdisc: %s", verify_result.stderr,
        )

    logger.info(
        "QoS simulation: 5QI=%s → %.2fms netem delay "
        "(arp=%.2f, contention=%.2f, gbr_rates=%s, "
        "effective_ul=%sMbps, effective_dl=%sMbps, desc='%s')",
        qos.five_qi,
        delay,
        arp_factor,
        contention_factor,
        has_gbr_rates,
        effective_ul,
        effective_dl,
        description,
    )

    return SimulationResult(
        five_qi=qos.five_qi,
        delay_ms=delay,
        is_gbr=is_gbr,
        pdb_ms=pdb_ms,
        description=description,
        arp_priority=qos.arp_priority,
        has_gbr_rates=has_gbr_rates,
        contention_level=contention_level,
        arp_factor=arp_factor,
        contention_factor=contention_factor,
        requested_ambr_ul_mbps=qos.ambr_ul,
        requested_ambr_dl_mbps=qos.ambr_dl,
        requested_gbr_ul_mbps=qos.gbr_ul,
        requested_gbr_dl_mbps=qos.gbr_dl,
        effective_shaping_ul_mbps=effective_ul,
        effective_shaping_dl_mbps=effective_dl,
        throughput_shaping_applied=throughput_shaping_applied,
        throughput_shaping_policy=THROUGHPUT_SHAPING_POLICY,
    )
