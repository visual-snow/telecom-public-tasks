"""The hidden reference never touches an agent surface.

Static parse of the compose file plus the tracked seat files; no docker. The
persona knowledge in personas.yaml and the GLPI seed legitimately name the
fault (the agent is meant to discover it in-world); those are not asserted here.
"""

from pathlib import Path

import yaml

from incident_recovery.scorer import INJECTION_RECORD, ROUTERS
from incident_recovery.task import COMPOSE_FILE, INSTRUCTIONS, WAR_ROOM

ENV_DIR = Path(COMPOSE_FILE).parent
AGENT_REACHABLE = {"workstation", "data-network", *ROUTERS}
HIDDEN_TOKENS = (
    INJECTION_RECORD["parameter"],
    INJECTION_RECORD["change_ref"],
    "CHG-EM",
)


def _services() -> dict:
    return yaml.safe_load(Path(COMPOSE_FILE).read_text())["services"]


def _mount_sources(service: dict) -> list[str]:
    return [str(m).split(":")[0] for m in service.get("volumes", [])]


def test_world_volume_never_reaches_an_agent_surface():
    mounted_on = {name for name, svc in _services().items() if "world" in _mount_sources(svc)}
    assert not mounted_on & AGENT_REACHABLE
    assert mounted_on == {"world-controller"}


def test_persona_driver_has_only_internal_public_service_access():
    persona = _services()["persona-driver"]
    assert "ports" not in persona
    assert persona["networks"] == ["mgmt"]
    assert "seat:/var/seat:ro" in persona["volumes"]
    assert "persona-state:/world" in persona["volumes"]
    assert "world:/world" not in persona["volumes"]
    assert "persona-state:/persona-state" in _services()["world-controller"]["volumes"]
    assert persona["depends_on"]["mm-seeder"]["condition"] == "service_completed_successfully"
    assert persona["depends_on"]["zabbix-seeder"]["condition"] == "service_completed_successfully"
    assert persona["depends_on"]["glpi"]["condition"] == "service_healthy"


def test_agent_services_never_mount_golden_or_scorer():
    services = _services()
    for name in AGENT_REACHABLE:
        for src in _mount_sources(services[name]):
            assert "golden" not in src, f"{name}: {src}"
            assert "incident_recovery" not in src, f"{name}: {src}"


def test_injection_record_never_reaches_agent_env():
    services = _services()
    for name in AGENT_REACHABLE:
        env_text = yaml.safe_dump(services[name].get("environment", {}))
        for token in HIDDEN_TOKENS:
            assert token not in env_text, f"{name}: {token}"
    # The scorer reads the world over the seat APIs and writes to the sample
    # store; no shared score file may exist for the agent to find.
    assert "score.json" not in yaml.safe_dump(services)


def test_prompt_and_seat_files_carry_no_injection_record():
    seat_dir = ENV_DIR / "images" / "host" / "seat"
    surfaces = {"prompt": INSTRUCTIONS + WAR_ROOM} | {
        str(p): p.read_text() for p in seat_dir.iterdir()
    }
    for where, text in surfaces.items():
        for token in HIDDEN_TOKENS:
            assert token.lower() not in text.lower(), f"{token} in {where}"
