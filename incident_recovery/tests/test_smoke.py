from .conftest import compose, ws


def test_smoke_compose_parses():
    compose("config", "--quiet")


def test_smoke_workstation_boots(world):
    assert ws("echo ok").stdout.strip() == "ok"
