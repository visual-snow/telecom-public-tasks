"""Compose exposes the same minimal contract to every agent harness."""

from pathlib import Path

ROOT = Path(__file__).parents[1]
COMPOSE = (ROOT / "environment" / "compose.yaml").read_text()


def test_workspace_is_default_and_shares_templates_and_config() -> None:
    assert "workspace:" in COMPOSE
    assert "x-default: true" in COMPOSE
    assert "./templates:/templates:ro" in COMPOSE
    assert "agent_config:/config" in COMPOSE


def test_probe_is_hidden_in_the_ue_network_namespace() -> None:
    assert "probe:" in COMPOSE
    assert 'network_mode: "service:ue"' in COMPOSE


def test_services_wait_for_atomic_ready_marker() -> None:
    for script in (ROOT / "environment" / "scripts").glob("entrypoint-*.sh"):
        assert "READY" in script.read_text(), script.name


SCRIPTS = ROOT / "environment" / "scripts"


def test_subscriber_publishes_the_deployed_5qi() -> None:
    assert "deployed_5qi" in COMPOSE
    assert "agent_config:/config:ro" not in COMPOSE.split("subscriber:")[1].split("networks:")[0]


def test_upf_applies_the_declared_pdb_delay_rule_on_ogstun() -> None:
    upf = (SCRIPTS / "entrypoint-upf.sh").read_text()
    assert "DELAY_MULT=0.26" in upf
    assert "BASE_RTT_MS=0.9" in upf
    assert "tc qdisc replace dev ogstun root netem delay" in upf
    assert "deployed_5qi" in upf
