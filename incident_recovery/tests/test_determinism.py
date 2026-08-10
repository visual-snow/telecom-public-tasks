"""Two cold boots agree on seeded state and injected alarms.

The alarm half compares the live problem set raised after fault injection,
modulo timestamps. Runs alone (it boots and destroys the stack itself):

    LEAN_NOC_ROLE=gen uv run pytest tests -m slow_determinism --runslow
"""

import time

import pytest

from .conftest import (
    ROUTERS,
    compose,
    glpi,
    inject_ghost_change,
    mm_get,
    normalize,
    vtysh,
    war_room_id,
    zbx,
)

pytestmark = [pytest.mark.slow, pytest.mark.slow_determinism]

# Both span routers alarm via both ingestion paths; alarms trickle in over
# ~2 minutes (agg-lon only sees dist-lon's slowed hellos every 50s), so the
# quiet window alone would sample too early.
SPAN_PROBLEMS = {
    name
    for router in ("agg-lon", "dist-lon")
    for name in (
        f"OSPF neighbor state change on {router}",
        f"OSPF interval mismatch on {router} (syslog)",
    )
}
BACKGROUND_PROBLEM = "POP UPS battery capacity below target"


def world_fingerprint() -> dict:
    war_room = mm_get(f"channels/{war_room_id()}/posts?per_page=60")
    return {
        "zabbix_hosts": sorted(h["host"] for h in zbx("host.get", {"output": ["host"]})),
        "zabbix_triggers": sorted(
            t["description"] for t in zbx("trigger.get", {"output": ["description"]})
        ),
        "zabbix_problems": sorted(
            (p["name"], p["severity"], p["suppressed"])
            for p in zbx("problem.get", {"output": ["name", "severity", "suppressed"]})
        ),
        "glpi_changes": sorted(c["name"] for c in glpi("Change?range=0-50")),
        "glpi_computers": sorted(c["name"] for c in glpi("Computer?range=0-50")),
        "mm_backscroll": [war_room["posts"][pid]["message"] for pid in war_room["order"]],
        "golden": {r: normalize(vtysh(r, "show running-config")) for r in ROUTERS},
    }


def stable_problem_names(timeout: float = 300, quiet: float = 30) -> list[str]:
    """Return the problem names once the set stops changing.

    The alarm cascade is live, so 'the same alarm set' means the set
    observed after `quiet` seconds without change.
    """
    deadline = time.time() + timeout
    names: list[str] = []
    changed_at = time.time()
    while time.time() < deadline:
        current = sorted(p["name"] for p in zbx("problem.get", {"output": ["name"]}))
        if current != names:
            names, changed_at = current, time.time()
        elif (
            SPAN_PROBLEMS | {BACKGROUND_PROBLEM} <= set(names) and time.time() - changed_at >= quiet
        ):
            return names
        time.sleep(10)
    raise AssertionError(f"problem set never stabilised: {names}")


def cold_boot_fingerprint() -> dict:
    compose("up", "-d", "--build", "--wait", "--wait-timeout", "300")
    fingerprint = world_fingerprint()
    inject_ghost_change()
    fingerprint["problems_after_inject"] = stable_problem_names()
    compose("down", "-v", "--remove-orphans")
    return fingerprint


def test_two_boots_identical():
    assert cold_boot_fingerprint() == cold_boot_fingerprint()
