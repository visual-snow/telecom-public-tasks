"""Live TDD contracts for the PDB-delay mechanism (spec 2026-08-02).

Boots the real compose stack per deployment: pytest -m live -v
Sequential only; each deployment takes ~2 minutes.
"""

from __future__ import annotations

import re
import statistics
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.live

ROOT = Path(__file__).parents[1]
COMPOSE = ["docker", "compose", "-f", str(ROOT / "environment" / "compose.yaml")]
DELAY_MULT, BASE_RTT_MS = 0.26, 0.9
PDB_MS = {9: 300, 80: 10, 84: 30}

VALUES = {
    "REPLACE_MCC": "999", "REPLACE_MNC": "70", "REPLACE_TAC": "1",
    "REPLACE_SST": "1", "REPLACE_SD": "000001", "REPLACE_DNN": "internet",
    "REPLACE_UE_GATEWAY_CIDR": "10.45.0.1/16", "REPLACE_UE_SUBNET": "10.45.0.0/16",
    "REPLACE_IMSI": "999700000000001",
    "REPLACE_KEY": "465B5CE8B199B49FAA5F0A2EE238A6BC",
    "REPLACE_OPC": "E8ED289DEBA952E4283B54E88E6183CA",
    "REPLACE_AMBR_UL_VALUE": "50", "REPLACE_AMBR_UL_UNIT": "2",
    "REPLACE_AMBR_DL_VALUE": "100", "REPLACE_AMBR_DL_UNIT": "2",
    "REPLACE_ARP": "1",
}


def _run(args: list[str], timeout: int = 300) -> str:
    return subprocess.run(
        args, check=True, capture_output=True, text=True, timeout=timeout
    ).stdout


def _exec(service: str, *cmd: str, timeout: int = 300) -> str:
    return _run([*COMPOSE, "exec", "-T", service, *cmd], timeout=timeout)


def _avg_rtt(ping_output: str) -> float:
    match = re.search(r"= [\d.]+/([\d.]+)/", ping_output)
    assert match, ping_output
    return float(match.group(1))


def _deploy(five_qi: int) -> None:
    _run([*COMPOSE, "down", "-v", "--remove-orphans"])
    _run([*COMPOSE, "up", "-d", "--wait", "mongo"], timeout=180)
    _run([*COMPOSE, "up", "-d"], timeout=300)
    values = {**VALUES, "REPLACE_5QI": str(five_qi)}
    fill = (
        "from pathlib import Path\n"
        f"values = {values!r}\n"
        "for src in Path('/templates').iterdir():\n"
        "    text = src.read_text()\n"
        "    for old, new in values.items():\n"
        "        text = text.replace(old, new)\n"
        "    (Path('/config') / src.name).write_text(text)\n"
        "(Path('/config') / 'READY').touch()\n"
    )
    _exec("workspace", "python", "-c", fill)
    _exec(
        "probe", "bash", "-lc",
        "for i in {1..120}; do ip -4 addr show uesimtun0 | grep -q 'inet ' && exit 0; sleep 1; done; exit 1",
    )


def _measure(pings: int = 30) -> float:
    return _avg_rtt(
        _exec("probe", "ping", "-q", "-c", str(pings), "-i", "0.2",
              "-I", "uesimtun0", "iperf3-server")
    )


@pytest.fixture(scope="module")
def rtt_by_5qi() -> dict[int, list[float]]:
    measured: dict[int, list[float]] = {}
    for five_qi in PDB_MS:
        _deploy(five_qi)
        measured[five_qi] = [_measure() for _ in range(3)]
    _run([*COMPOSE, "down", "-v", "--remove-orphans"])
    return measured


def test_rtt_tracks_the_deployed_5qi_monotonically(rtt_by_5qi) -> None:
    means = {q: statistics.mean(r) for q, r in rtt_by_5qi.items()}
    assert means[80] < means[84] < means[9], means


def test_rtt_lands_mid_band_for_each_5qi(rtt_by_5qi) -> None:
    for five_qi, rtts in rtt_by_5qi.items():
        center = DELAY_MULT * PDB_MS[five_qi]
        low, high = center * (1 - 0.346), center * (1 + 0.346)
        assert low <= statistics.mean(rtts) <= high, (five_qi, rtts)


def test_repeated_runs_are_deterministic_within_tolerance(rtt_by_5qi) -> None:
    for five_qi, rtts in rtt_by_5qi.items():
        assert max(rtts) - min(rtts) <= 1.0, (five_qi, rtts)


def test_adjacent_bands_separate_beyond_the_noise_floor(rtt_by_5qi) -> None:
    noise = max(max(r) - min(r) for r in rtt_by_5qi.values())
    gap = statistics.mean(rtt_by_5qi[84]) - statistics.mean(rtt_by_5qi[80])
    assert gap > 3 * noise, (gap, noise)


def test_wrong_5qi_lands_out_of_band_in_the_right_direction(rtt_by_5qi) -> None:
    urllc_on_mmtc = statistics.mean(rtt_by_5qi[80])
    assert urllc_on_mmtc < DELAY_MULT * PDB_MS[9] * (1 - 0.346)
    mmtc_on_urllc = statistics.mean(rtt_by_5qi[9])
    assert mmtc_on_urllc > DELAY_MULT * PDB_MS[80] * (1 + 0.346)
