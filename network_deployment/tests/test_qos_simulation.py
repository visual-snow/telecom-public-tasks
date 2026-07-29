"""Tests for the QoS simulation layer (5QI + ARP + GBR → netem delay).

Tests cover:
  - FIVE_QI_TABLE completeness
  - 3-factor delay model (ARP, GBR protection, contention)
  - Discrimination between correct and wrong configurations
  - Edge cases (None, 0, unknown 5QI)
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from network_deployment.config import (
    ARP_BENEFIT_MAX,
    DEFAULT_SIMULATION_DELAY_MS,
    FIVE_QI_TABLE,
    GBR_PROTECTED_COEFF,
    GBR_UNPROTECTED_COEFF,
    NON_GBR_COEFF,
)
from network_deployment.sandbox import qos_simulation as qos_module
from network_deployment.sandbox.qos_simulation import (
    QoSConfig,
    _compute_arp_factor,
    _compute_contention_factor,
    _parse_rate_mbps,
    compute_simulation_delay,
)

# ---------------------------------------------------------------------------
# FIVE_QI_TABLE completeness
# ---------------------------------------------------------------------------


def test_five_qi_table_contains_standard_entries() -> None:
    """All key standardised 5QI values should be present."""
    required = {1, 2, 3, 4, 5, 6, 7, 8, 9, 65, 66, 67, 69, 70, 71, 72, 73, 79, 80, 82, 83, 84, 85, 86}
    assert required.issubset(FIVE_QI_TABLE.keys())


def test_five_qi_table_entries_have_positive_pdb() -> None:
    for qi, entry in FIVE_QI_TABLE.items():
        assert entry.pdb_ms > 0, f"5QI {qi} has non-positive PDB"


def test_five_qi_table_resource_types_are_valid() -> None:
    for qi, entry in FIVE_QI_TABLE.items():
        assert entry.resource_type in ("GBR", "Non-GBR"), (
            f"5QI {qi} has invalid resource_type '{entry.resource_type}'"
        )


# ---------------------------------------------------------------------------
# _parse_rate_mbps
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "rate_doc, expected",
    [
        ({"value": 100, "unit": 2}, 100.0),       # 100 Mbps
        ({"value": 1, "unit": 3}, 1000.0),         # 1 Gbps = 1000 Mbps
        ({"value": 500, "unit": 1}, 0.5),           # 500 Kbps = 0.5 Mbps
        ({"value": 1000000, "unit": 0}, 1.0),       # 1M bps = 1 Mbps
        (None, None),
        ({}, None),
        ({"value": 100}, None),                     # missing unit
        ({"unit": 2}, None),                        # missing value
        ({"value": "abc", "unit": 2}, None),        # non-numeric
    ],
)
def test_parse_rate_mbps(rate_doc, expected) -> None:
    assert _parse_rate_mbps(rate_doc) == expected


@pytest.mark.asyncio
async def test_read_subscriber_qos_parses_session_ambr(monkeypatch) -> None:
    class FakeMongo:
        async def exec(self, *_args: object, **_kwargs: object) -> SimpleNamespace:
            return SimpleNamespace(
                success=True,
                stderr="",
                stdout="""
                {
                  "ambr": {
                    "uplink": {"value": 50, "unit": 2},
                    "downlink": {"value": 60, "unit": 2}
                  },
                  "slice": [{
                    "session": [{
                      "ambr": {
                        "uplink": {"value": 2, "unit": 2},
                        "downlink": {"value": 10, "unit": 2}
                      },
                      "qos": {
                        "index": 80,
                        "arp": {"priority_level": 1},
                        "gbr": {
                          "uplink": {"value": 5, "unit": 2},
                          "downlink": {"value": 6, "unit": 2}
                        }
                      }
                    }]
                  }]
                }
                """,
            )

    monkeypatch.setattr(qos_module, "sandbox", lambda _name: FakeMongo())

    qos = await qos_module.read_subscriber_qos("999700000000001")

    assert qos.ambr_ul == pytest.approx(2.0)
    assert qos.ambr_dl == pytest.approx(10.0)
    assert qos.gbr_ul == pytest.approx(5.0)
    assert qos.gbr_dl == pytest.approx(6.0)


@pytest.mark.asyncio
async def test_apply_qos_simulation_shapes_to_minimum_positive_gbr_and_ambr(monkeypatch) -> None:
    qos = QoSConfig(five_qi=80, arp_priority=1, gbr_ul=5.0, gbr_dl=6.0)
    qos.ambr_ul = 2.0
    qos.ambr_dl = 10.0
    monkeypatch.setattr(
        qos_module,
        "read_subscriber_qos",
        AsyncMock(return_value=qos),
    )
    commands: list[str] = []

    class FakeUpf:
        async def exec(self, cmd: list[str], **_kwargs: object) -> SimpleNamespace:
            if cmd[:2] == ["sh", "-c"]:
                commands.append(cmd[2])
            return SimpleNamespace(
                success=True,
                stderr="",
                stdout="qdisc netem 10: dev ogstun parent 1:1 delay 2.125ms",
            )

    monkeypatch.setattr(qos_module, "sandbox", lambda _name: FakeUpf())

    result = await qos_module.apply_qos_simulation("999700000000001")

    assert result.requested_ambr_ul_mbps == pytest.approx(2.0)
    assert result.requested_ambr_dl_mbps == pytest.approx(10.0)
    assert result.requested_gbr_ul_mbps == pytest.approx(5.0)
    assert result.requested_gbr_dl_mbps == pytest.approx(6.0)
    assert result.effective_shaping_ul_mbps == pytest.approx(2.0)
    assert result.effective_shaping_dl_mbps == pytest.approx(6.0)
    assert result.throughput_shaping_applied is True
    assert result.throughput_shaping_policy.startswith("effective_rate=min")
    joined_commands = "\n".join(commands)
    assert "tc qdisc replace dev ogstun root handle 1: tbf rate 6mbit" in joined_commands
    assert "tc qdisc replace dev ifb0 root handle 2: tbf rate 2mbit" in joined_commands


@pytest.mark.asyncio
async def test_apply_qos_simulation_shapes_to_ambr_without_positive_gbr(monkeypatch) -> None:
    qos = QoSConfig(five_qi=9, arp_priority=9)
    qos.ambr_ul = 4.0
    qos.ambr_dl = 7.0
    monkeypatch.setattr(
        qos_module,
        "read_subscriber_qos",
        AsyncMock(return_value=qos),
    )

    class FakeUpf:
        async def exec(self, *_args: object, **_kwargs: object) -> SimpleNamespace:
            return SimpleNamespace(success=True, stderr="", stdout="")

    monkeypatch.setattr(qos_module, "sandbox", lambda _name: FakeUpf())

    result = await qos_module.apply_qos_simulation("999700000000001")

    assert result.effective_shaping_ul_mbps == pytest.approx(4.0)
    assert result.effective_shaping_dl_mbps == pytest.approx(7.0)
    assert result.throughput_shaping_applied is True


# ---------------------------------------------------------------------------
# _compute_arp_factor
# ---------------------------------------------------------------------------


class TestARPFactor:
    """ARP factor scales linearly from 0.85 (priority=1) to 1.0 (priority=15)."""

    def test_arp_priority_1_gives_maximum_benefit(self) -> None:
        factor = _compute_arp_factor(1)
        assert factor == pytest.approx(1.0 - ARP_BENEFIT_MAX)  # 0.85

    def test_arp_priority_15_gives_no_benefit(self) -> None:
        factor = _compute_arp_factor(15)
        assert factor == pytest.approx(1.0)

    def test_arp_priority_8_gives_midpoint(self) -> None:
        factor = _compute_arp_factor(8)
        expected = 1.0 - ARP_BENEFIT_MAX * (15 - 8) / 14
        assert factor == pytest.approx(expected)

    @pytest.mark.parametrize("arp", [1, 5, 8, 12, 15])
    def test_arp_factor_in_valid_range(self, arp: int) -> None:
        factor = _compute_arp_factor(arp)
        assert 1.0 - ARP_BENEFIT_MAX <= factor <= 1.0

    def test_arp_factor_is_monotonically_increasing(self) -> None:
        factors = [_compute_arp_factor(p) for p in range(1, 16)]
        for i in range(len(factors) - 1):
            assert factors[i] <= factors[i + 1]

    @pytest.mark.parametrize("arp", [None, 0, -1, 16, 100])
    def test_arp_factor_invalid_returns_1(self, arp) -> None:
        assert _compute_arp_factor(arp) == 1.0


# ---------------------------------------------------------------------------
# _compute_contention_factor
# ---------------------------------------------------------------------------


class TestContentionFactor:
    """Contention factor depends on GBR reservation quality."""

    def test_no_contention_always_returns_1(self) -> None:
        entry = FIVE_QI_TABLE[80]  # GBR
        assert _compute_contention_factor(entry, True, 0.0) == 1.0
        assert _compute_contention_factor(entry, False, 0.0) == 1.0
        entry_ngbr = FIVE_QI_TABLE[9]  # Non-GBR
        assert _compute_contention_factor(entry_ngbr, False, 0.0) == 1.0

    def test_gbr_with_rates_minimal_impact(self) -> None:
        entry = FIVE_QI_TABLE[80]
        factor = _compute_contention_factor(entry, True, 0.75)
        expected = 1.0 + GBR_PROTECTED_COEFF * 0.75
        assert factor == pytest.approx(expected)
        assert factor < 1.1  # Less than 10% increase at hard

    def test_gbr_without_rates_moderate_impact(self) -> None:
        entry = FIVE_QI_TABLE[3]
        factor = _compute_contention_factor(entry, False, 0.75)
        expected = 1.0 + GBR_UNPROTECTED_COEFF * 0.75
        assert factor == pytest.approx(expected)

    def test_non_gbr_significant_impact(self) -> None:
        entry = FIVE_QI_TABLE[9]
        factor = _compute_contention_factor(entry, False, 0.75)
        expected = 1.0 + NON_GBR_COEFF * 0.75
        assert factor == pytest.approx(expected)
        assert factor > 1.5  # More than 50% increase at hard

    def test_contention_clamped_to_01(self) -> None:
        entry = FIVE_QI_TABLE[80]
        # Negative → 0 → factor = 1.0
        assert _compute_contention_factor(entry, True, -0.5) == 1.0
        # > 1.0 → clamped to 1.0
        assert _compute_contention_factor(entry, True, 2.0) == pytest.approx(
            1.0 + GBR_PROTECTED_COEFF * 1.0
        )


# ---------------------------------------------------------------------------
# compute_simulation_delay — core 3-factor model
# ---------------------------------------------------------------------------


class TestComputeSimulationDelay:
    """Base delay = PDB/4, modified by ARP and contention factors."""

    @pytest.mark.parametrize(
        "five_qi, expected_base",
        [
            (3, 50 / 4),        # Real Time Gaming → 12.5ms
            (9, 300 / 4),       # best-effort → 75ms
            (80, 10 / 4),       # low-latency eMBB → 2.5ms
            (85, 5 / 4),        # electricity distribution → 1.25ms
            (84, 30 / 4),       # ITS → 7.5ms
            (1, 100 / 4),       # conversational voice → 25ms
            (70, 200 / 4),      # mission critical data → 50ms
            (71, 500 / 4),      # massive IoT → 125ms
            (72, 1000 / 4),     # massive IoT (low priority) → 250ms
        ],
    )
    def test_base_delay_no_factors(self, five_qi: int, expected_base: float) -> None:
        """With ARP=None and no contention, delay = PDB/4."""
        qos = QoSConfig(five_qi=five_qi)
        assert compute_simulation_delay(qos) == pytest.approx(expected_base)

    def test_arp_reduces_delay(self) -> None:
        qos_best = QoSConfig(five_qi=80, arp_priority=1)
        qos_worst = QoSConfig(five_qi=80, arp_priority=15)
        delay_best = compute_simulation_delay(qos_best)
        delay_worst = compute_simulation_delay(qos_worst)
        assert delay_best < delay_worst
        assert delay_best == pytest.approx(2.5 * 0.85)
        assert delay_worst == pytest.approx(2.5 * 1.0)

    def test_gbr_protection_under_contention(self) -> None:
        """GBR with rates should degrade less than without under contention."""
        qos_protected = QoSConfig(five_qi=80, arp_priority=8, gbr_dl=10.0)
        qos_unprotected = QoSConfig(five_qi=80, arp_priority=8)
        contention = 0.75

        delay_protected = compute_simulation_delay(qos_protected, contention)
        delay_unprotected = compute_simulation_delay(qos_unprotected, contention)
        assert delay_protected < delay_unprotected

    def test_non_gbr_degrades_most_under_contention(self) -> None:
        """Non-GBR should degrade more than GBR under contention."""
        qos_gbr = QoSConfig(five_qi=3, arp_priority=8, gbr_dl=10.0)
        qos_ngbr = QoSConfig(five_qi=9, arp_priority=8)
        contention = 0.75

        delay_gbr = compute_simulation_delay(qos_gbr, contention)
        delay_ngbr = compute_simulation_delay(qos_ngbr, contention)

        # Scale by base delay to compare relative degradation
        base_gbr = FIVE_QI_TABLE[3].pdb_ms / 4
        base_ngbr = FIVE_QI_TABLE[9].pdb_ms / 4
        ratio_gbr = delay_gbr / base_gbr
        ratio_ngbr = delay_ngbr / base_ngbr
        assert ratio_ngbr > ratio_gbr


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


class TestEdgeCases:
    def test_none_five_qi_returns_default(self) -> None:
        assert compute_simulation_delay(QoSConfig()) == DEFAULT_SIMULATION_DELAY_MS

    def test_zero_five_qi_returns_default(self) -> None:
        assert compute_simulation_delay(QoSConfig(five_qi=0)) == DEFAULT_SIMULATION_DELAY_MS

    def test_unknown_five_qi_returns_default(self) -> None:
        assert compute_simulation_delay(QoSConfig(five_qi=256)) == DEFAULT_SIMULATION_DELAY_MS

    def test_negative_five_qi_returns_default(self) -> None:
        assert compute_simulation_delay(QoSConfig(five_qi=-1)) == DEFAULT_SIMULATION_DELAY_MS


# ---------------------------------------------------------------------------
# Discrimination — correct full config vs wrong 5QI
# ---------------------------------------------------------------------------


class TestDiscrimination:
    """Verify the model produces meaningful score separation."""

    def test_correct_5qi80_much_lower_than_wrong_5qi3(self) -> None:
        """5QI=80 correct config should produce much lower delay than wrong 5QI=3."""
        correct = QoSConfig(five_qi=80, arp_priority=1, gbr_dl=10.0)
        wrong = QoSConfig(five_qi=3, arp_priority=15)

        delay_correct = compute_simulation_delay(correct, contention_level=0.5)
        delay_wrong = compute_simulation_delay(wrong, contention_level=0.5)

        assert delay_wrong > 4 * delay_correct  # Strong separation

    def test_gbr_matters_under_load(self) -> None:
        """Under hard contention, GBR+rates should give meaningfully lower delay."""
        full_config = QoSConfig(five_qi=80, arp_priority=1, gbr_dl=10.0, gbr_ul=5.0)
        partial_config = QoSConfig(five_qi=80, arp_priority=15)

        hard_contention = 0.75
        delay_full = compute_simulation_delay(full_config, hard_contention)
        delay_partial = compute_simulation_delay(partial_config, hard_contention)

        assert delay_partial > delay_full
        # With hard contention, partial (GBR unprotected + worst ARP) should
        # be noticeably higher than full (GBR protected + best ARP)
        assert delay_partial / delay_full > 1.3

    @pytest.mark.parametrize(
        "five_qi, min_bound, max_bound",
        [
            (85, 0.5, 2.5),
            (80, 1.6, 3.6),
            (84, 5.1, 10.5),
            (3, 8.5, 17.5),
            (70, 34.0, 70.0),
            (71, 85.0, 175.0),
            (72, 170.0, 350.0),
        ],
    )
    def test_perfect_config_within_bounds(
        self, five_qi: int, min_bound: float, max_bound: float
    ) -> None:
        """Perfect config (ARP=1, GBR set) should land within proposed bounds at all levels."""
        qos = QoSConfig(five_qi=five_qi, arp_priority=1, gbr_dl=10.0, gbr_ul=5.0)
        for level in [0.0, 0.25, 0.50, 0.75]:
            delay = compute_simulation_delay(qos, contention_level=level)
            assert min_bound <= delay <= max_bound, (
                f"5QI={five_qi} at contention={level}: delay={delay:.2f} "
                f"outside [{min_bound}, {max_bound}]"
            )

    @pytest.mark.parametrize(
        "five_qi, max_bound",
        [
            (80, 3.6),
            (3, 17.5),
        ],
    )
    def test_wrong_5qi_exceeds_bounds(self, five_qi: int, max_bound: float) -> None:
        """Wrong 5QI (much higher PDB) should exceed the target bounds."""
        # If target is 5QI=80 (PDB=10ms), picking 5QI=3 (PDB=50ms) is wrong
        # If target is 5QI=3 (PDB=50ms), picking 5QI=9 (PDB=300ms) is wrong
        wrong_qi = 3 if five_qi == 80 else 9
        wrong_qos = QoSConfig(five_qi=wrong_qi, arp_priority=15)
        delay = compute_simulation_delay(wrong_qos, contention_level=0.0)
        assert delay > max_bound
