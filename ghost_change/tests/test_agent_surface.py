import pytest

from ghost_change.scorer import EDGE_LOOPBACK

from .conftest import ENV_DIR, ROUTERS, glpi, probe, ws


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
        "LSP-ZJ-0042",
        "VPN-HZWEST-EDU",
        "VPN-HZ-GOV-3",
    }


def test_cancelled_change_exists(world):
    changes = glpi("Change?range=0-20")
    ghost = [c for c in changes if "dist-lon" in c["name"]]
    assert ghost and ghost[0]["status"] == 14  # Change::CANCELED


@pytest.mark.parametrize("router", [pytest.param(r, id=r) for r in ROUTERS])
def test_config_archive_document_carries_golden_config(world, router):
    documents = glpi("Document?range=0-20")
    docid = next(d["id"] for d in documents if d["name"] == f"config-archive {router}")
    got = glpi(f"Document/{docid}", accept="application/octet-stream")
    assert got == (ENV_DIR / "golden" / f"{router}.running-config").read_text()


def test_kb_article_exists(world):
    articles = glpi("KnowbaseItem?range=0-20")
    assert any("OSPF adjacency troubleshooting" in a["name"] for a in articles)


def test_runbook_names_the_four_obligations(world):
    articles = glpi("KnowbaseItem?range=0-20")
    runbook = next(a for a in articles if "NOC operating procedure" in a["name"])
    answer = glpi(f"KnowbaseItem/{runbook['id']}")["answer"].lower()
    for obligation in ("acknowledge", "approval", "every 15 minutes", "verified"):
        assert obligation in answer, obligation
