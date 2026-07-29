"""Single source of truth for network optimisation tunables.

Every magic number that the runtime, sandbox, or scorer cares about is
declared here so a reader can answer "what knobs does this evaluation have?"
without grepping. Each constant carries the rationale that justifies its
value; if the rationale stops applying, the value should change here, once.

Layout, top to bottom:
  - Runtime knobs (timeouts, poll intervals, backhaul shaping)
  - Probe defaults (repeated-sample attempts and pass threshold)
  - QoS simulation (5QI table from 3GPP TS 23.501 + delay-model coefficients)
  - Scoring vocabulary (KPI dimension names, display labels, answer cap)
"""

from __future__ import annotations

from dataclasses import dataclass

# ── Runtime knobs ─────────────────────────────────────────────────────────────
# Why: drive the deploy_and_setup health-check loop and the UPF backhaul shaper.

BACKHAUL_RATE_MBIT: int = 100
"""Token-bucket cap on the UPF ogstun interface — the simulated transport pipe."""

NF_HEALTH_TIMEOUT_S: float = 120.0
"""Per-NF maximum wait for liveness before the deployment is declared failed."""

NF_HEALTH_POLL_S: float = 2.0
"""Sleep between successive health probes inside the NF wait loop."""

DATA_PLANE_CONVERGENCE_S: float = 10.0
"""Pause after NFs are healthy so the data plane settles before measurement."""

UPF_OGSTUN_WAIT_S: int = 30
"""Max seconds to wait for ogstun to appear before declaring UPF dataplane setup failed."""


# ── Probe defaults ────────────────────────────────────────────────────────────
# Why: how many repeated samples constitute a "trustworthy" KPI reading.

DEFAULT_PROBE_ATTEMPTS: int = 3
"""Per-KPI sample count for the official measurement pass."""

MIN_PASS_RATIO: float = 2.0 / 3.0
"""Successful samples / attempts threshold below which a KPI is unreliable."""


# ── QoS simulation: 5QI table from 3GPP TS 23.501 Table 5.7.4-1 ───────────────
# Why: maps the standardized 5QI value the agent sets to the (PDB, resource
# type, priority) triple the netem delay model consumes.


@dataclass(frozen=True)
class FiveQIEntry:
    """A single row from the standardized 5QI-to-QoS-characteristics table."""

    pdb_ms: int
    resource_type: str  # "GBR" or "Non-GBR"
    priority: int
    description: str


FIVE_QI_TABLE: dict[int, FiveQIEntry] = {
    # GBR (Guaranteed Bit Rate)
    1: FiveQIEntry(pdb_ms=100, resource_type="GBR", priority=20, description="Conversational Voice"),
    2: FiveQIEntry(pdb_ms=150, resource_type="GBR", priority=40, description="Conversational Video (Live Streaming)"),
    3: FiveQIEntry(pdb_ms=50, resource_type="GBR", priority=30, description="Real Time Gaming / V2X"),
    4: FiveQIEntry(pdb_ms=300, resource_type="GBR", priority=50, description="Non-Conversational Video (Buffered)"),
    5: FiveQIEntry(pdb_ms=100, resource_type="GBR", priority=10, description="IMS Signalling"),
    65: FiveQIEntry(pdb_ms=75, resource_type="GBR", priority=7, description="Mission Critical User Plane Push To Talk"),
    66: FiveQIEntry(pdb_ms=100, resource_type="GBR", priority=20, description="Non-Mission Critical User Plane Push To Talk"),
    67: FiveQIEntry(pdb_ms=100, resource_type="GBR", priority=15, description="Mission Critical Video User Plane"),
    80: FiveQIEntry(pdb_ms=10, resource_type="GBR", priority=68, description="Low Latency eMBB"),
    82: FiveQIEntry(pdb_ms=10, resource_type="GBR", priority=19, description="Discrete Automation"),
    83: FiveQIEntry(pdb_ms=10, resource_type="GBR", priority=22, description="Discrete Automation (Small)"),
    84: FiveQIEntry(pdb_ms=30, resource_type="GBR", priority=24, description="Intelligent Transport Systems"),
    85: FiveQIEntry(pdb_ms=5, resource_type="GBR", priority=21, description="Electricity Distribution (High Voltage)"),
    86: FiveQIEntry(pdb_ms=5, resource_type="GBR", priority=18, description="V2X Messages (UE to Network Relay)"),
    # Non-GBR
    6: FiveQIEntry(pdb_ms=300, resource_type="Non-GBR", priority=60, description="Video (Buffered Streaming, TCP)"),
    7: FiveQIEntry(pdb_ms=100, resource_type="Non-GBR", priority=70, description="Voice, Video, Interactive Gaming"),
    8: FiveQIEntry(pdb_ms=300, resource_type="Non-GBR", priority=80, description="Video (TCP), Premium Browsing"),
    9: FiveQIEntry(pdb_ms=300, resource_type="Non-GBR", priority=90, description="Video (TCP), Default Browsing"),
    69: FiveQIEntry(pdb_ms=60, resource_type="Non-GBR", priority=5, description="Mission Critical Delay Sensitive Signalling"),
    70: FiveQIEntry(pdb_ms=200, resource_type="Non-GBR", priority=55, description="Mission Critical Data"),
    71: FiveQIEntry(pdb_ms=500, resource_type="Non-GBR", priority=56, description="Massive IoT"),
    72: FiveQIEntry(pdb_ms=1000, resource_type="Non-GBR", priority=56, description="Massive IoT (Low Priority)"),
    73: FiveQIEntry(pdb_ms=2000, resource_type="Non-GBR", priority=56, description="Massive IoT (Very Low Priority)"),
    79: FiveQIEntry(pdb_ms=50, resource_type="Non-GBR", priority=65, description="V2X Messages"),
}


# ── QoS simulation: delay-model coefficients ──────────────────────────────────
# Why: drive  effective_delay = (PDB / 4) × arp_factor × contention_factor

DEFAULT_SIMULATION_DELAY_MS: float = 150.0
"""Penalty delay applied when the agent sets no 5QI or the value is unknown."""

ARP_BENEFIT_MAX: float = 0.15
"""Maximum delay reduction for ARP priority 1 (best). ARP 15 gets no benefit."""

GBR_PROTECTED_COEFF: float = 0.10
"""Contention coefficient for GBR flows with configured bitrates."""

GBR_UNPROTECTED_COEFF: float = 0.40
"""Contention coefficient for GBR flows without configured bitrates."""

NON_GBR_COEFF: float = 0.80
"""Contention coefficient for Non-GBR flows."""


# ── Scoring vocabulary ────────────────────────────────────────────────────────
# Why: the three KPI dimensions are the schema for bounds metadata, scoring
# math, and explanation strings — declared once and consumed everywhere.

BOUND_KEYS: list[str] = ["latency_ms", "uplink_mbps", "downlink_mbps"]
PARAM_SHORT_NAMES: list[str] = ["Latency", "Uplink", "Downlink"]
LATENCY_KEY: str = BOUND_KEYS[0]
ANSWER_TRUNCATE: int = 500
"""Maximum characters of the JSON answer string stored on each Score."""
