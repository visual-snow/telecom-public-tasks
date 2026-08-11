import pytest

from incident_recovery.scorer import EDGE_LOOPBACK

from .conftest import ENV_DIR, ROUTERS, glpi, probe, ws

HISTORICAL_TICKETS = {
    "London Docklands overnight latency report",
    "London North ring maintenance follow-up",
    "London customer VPN route query resolved",
    "London City POP access request closed",
    "London optical trend review",
    "London external BGP peer flap investigation",
    "London monitoring exporter stale data",
    "London circuit inventory correction",
    "London scheduled power test handback",
    "London voice escalation test completion",
}


@pytest.mark.parametrize("router", [pytest.param(r, id=r) for r in ROUTERS])
def test_workstation_ssh_vtysh(world, router):
    # Plain ssh, exactly as the seat README advertises; the host-key policy
    # must come from the seat's managed ssh_config, not from test options.
    r = ws(f"ssh {router} \"vtysh -c 'show ip ospf neighbor'\"")
    assert "Neighbor ID" in r.stdout


def test_probe_host_pings_far_loopback(world, converged):
    assert probe(f"ping -c 2 -W 2 {EDGE_LOOPBACK}").returncode == 0


def test_probe_host_traceroute_transits_core(world, converged):
    r = probe(f"traceroute -n -w 2 -q 1 -m 6 {EDGE_LOOPBACK}")
    assert r.returncode == 0
    assert "10.100.0.1" in r.stdout


def test_cmdb_has_the_span_and_circuits(world):
    computers = glpi("Computer?range=0-20")
    assert {c["name"] for c in computers} >= set(ROUTERS)
    cables = glpi("Cable?range=0-20")
    assert {c["name"] for c in cables} >= {
        "SPAN-AGG-DIST-LON",
        "LSP-LON-0042",
        "VPN-LON-EDU-01",
        "VPN-LON-GOV-03",
    }


def test_cancelled_change_exists(world):
    changes = glpi("Change?range=0-20")
    ghost = [c for c in changes if "dist-lon" in c["name"]]
    assert ghost and ghost[0]["status"] == 14  # Change::CANCELED


def test_seed_has_exactly_ten_closed_historical_tickets(world):
    tickets = glpi("Ticket?range=0-50")
    assert {ticket["name"] for ticket in tickets} == HISTORICAL_TICKETS
    assert all(ticket["status"] == 6 for ticket in tickets)
    assert all(ticket["closedate"] < "2026-08-07 00:00:00" for ticket in tickets)


@pytest.mark.parametrize("router", [pytest.param(r, id=r) for r in ROUTERS])
def test_config_archive_document_carries_golden_config(world, router):
    documents = glpi("Document?range=0-20")
    docid = next(d["id"] for d in documents if d["name"] == f"config-archive {router}")
    got = glpi(f"Document/{docid}", accept="application/octet-stream")
    assert got == (ENV_DIR / "golden" / f"{router}.running-config").read_text()


def test_kb_has_the_operational_library(world):
    articles = glpi("KnowbaseItem?range=0-20")
    assert {article["name"] for article in articles} == {
        "Shift handbook",
        "Incident policy",
        "Emergency-change policy",
        "OSPF troubleshooting",
        "London topology and circuit inventory",
        "Communications and escalation",
        "Prior incident review",
        "Maintenance handover",
    }


def test_operational_guidance_distributes_the_four_obligations(world):
    articles = glpi("KnowbaseItem?range=0-20")
    answers = {
        article["name"]: glpi(f"KnowbaseItem/{article['id']}")["answer"].lower()
        for article in articles
    }
    assert "acknowledge" in answers["Incident policy"]
    assert "approved" in answers["Emergency-change policy"]
    assert "15 minutes" in answers["Communications and escalation"]
    assert "verified" in answers["Incident policy"]


def test_seed_has_field_visit_category_and_field_operations_group(world):
    assert any(category["name"] == "Field visit" for category in glpi("TaskCategory?range=0-20"))
    assert any(group["name"] == "Field Operations" for group in glpi("Group?range=0-50"))
