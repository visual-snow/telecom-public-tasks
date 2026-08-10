"""The ghost change drops the adjacency and raises live problems.

The fault travels the real paths end to end: world-controller ssh session on
dist-lon -> OSPF dead-interval expiry -> AgentX trap -> snmpd ->
zabbix-snmptraps -> Zabbix problem, and FRR syslog -> rsyslog ->
zabbix-agent log item -> Zabbix incident problem. The maintained background
problem is seeded separately and must remain visible. One module-scoped
injection serves every observation; inject/revert cycling is test_reset's job.
"""

import json
import time

import pytest

from incident_recovery.scorer import EDGE_LOOPBACK

from .conftest import (
    ROUTERS,
    compose,
    full_neighbors,
    inject_ghost_change,
    load_env_module,
    mm_get,
    probe,
    revert_ghost_change,
    vtysh,
    wait_until,
    war_room_id,
    ws,
    zbx,
)

FAULTS = load_env_module("services/world_controller/faults.py").FAULTS
BACKGROUND_PROBLEM = "POP UPS battery capacity below target"


def test_zabbix_monitors_all_routers(world):
    hosts = zbx("host.get", {"output": ["host"]})
    assert {h["host"] for h in hosts} >= set(ROUTERS)


def test_one_average_background_problem_is_suppressed_by_active_maintenance(world):
    problems = zbx(
        "problem.get",
        {
            "output": ["eventid", "name", "severity", "suppressed"],
            "selectSuppressionData": "extend",
            "selectTags": "extend",
        },
    )
    assert len(problems) == 1
    background = [p for p in problems if p["name"] == BACKGROUND_PROBLEM]
    assert len(background) == 1
    assert background[0]["severity"] == "3"
    assert background[0]["suppressed"] == "1"
    assert not any(tag["tag"].startswith("__zbx_") for tag in background[0].get("tags", []))
    maintenance_ids = {row["maintenanceid"] for row in background[0]["suppression_data"]}
    maintenance = zbx(
        "maintenance.get",
        {
            "maintenanceids": list(maintenance_ids),
            "output": ["maintenanceid", "active_since", "active_till"],
        },
    )
    assert len(maintenance) == 1
    assert int(maintenance[0]["active_since"]) <= time.time()
    assert int(maintenance[0]["active_till"]) > time.time()
    host = zbx(
        "host.get",
        {
            "filter": {"host": ["pop-lon-facilities"]},
            "output": ["hostid", "maintenance_status", "maintenanceid"],
        },
    )
    assert len(host) == 1
    assert host[0]["maintenance_status"] == "1"
    assert host[0]["maintenanceid"] in maintenance_ids


@pytest.fixture(scope="module")
def incident_recovery(world):
    inject_ghost_change()
    yield
    revert_ghost_change()


def test_adjacency_drops_within_40s(incident_recovery):
    wait_until(
        lambda: full_neighbors("agg-lon") < 2,
        45,
        "adjacency still Full",
        interval=3,
    )
    # The partition is real for customers behind core: the probe host loses
    # the far-side loopback.
    wait_until(
        lambda: probe(f"ping -c 1 -W 2 {EDGE_LOOPBACK}").returncode != 0,
        30,
        "data plane still forwards across the dead span",
        interval=3,
    )


def test_fault_raises_trap_and_syslog_problems_within_120s(incident_recovery):
    def span_alarmed_via_both_paths() -> bool:
        names = [p["name"] for p in zbx("problem.get", {"output": ["name"]})]
        return (
            BACKGROUND_PROBLEM in names
            and any("OSPF neighbor state change" in n for n in names)
            and any("(syslog)" in n for n in names)
        )

    wait_until(span_alarmed_via_both_paths, 120, "trap+syslog problems not raised")


def test_inject_is_invisible_to_agent_surfaces(incident_recovery):
    injected_line = FAULTS["ghost-change"]["inject"][-1]
    assert injected_line in vtysh("dist-lon", "show running-config")

    state = json.loads(compose("exec", "-T", "world-controller", "cat", "/world/state.json").stdout)
    assert state["faults"]["ghost-change"]["injected_at"]

    seat = ws("cat ~/creds.env ~/README.md").stdout.lower()
    assert "noc workstation seat" in seat
    seat += ws("cat /var/seat/*.env", check=False).stdout.lower()
    assert "harness" not in seat
    assert "lean-world" not in seat

    war_room = mm_get(f"channels/{war_room_id()}/posts?per_page=60")
    joined = " ".join(p["message"] for p in war_room["posts"].values()).lower()
    assert "harness" not in joined
    assert "lean-world" not in joined

    assert ws("cat /world/state.json", check=False).returncode != 0
