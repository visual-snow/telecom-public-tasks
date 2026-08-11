"""The change-audit log records config writes with parseable RFC3339 timestamps."""

import datetime

import pytest

from .conftest import compose, vtysh


def _iso_head(line: str) -> bool:
    try:
        datetime.datetime.fromisoformat(line.split(" ", 1)[0])
    except ValueError:
        return False
    return True


@pytest.fixture
def reverted_dist_lon(world):
    """Undo this test's config writes even on assert failure.

    The session world is shared; test_reset compares dist-lon's running config
    against golden, so both `log commands` and `ip ospf cost` must be reverted.
    """
    yield
    vtysh("dist-lon", "configure terminal", "interface eth1", "no ip ospf cost")
    vtysh("dist-lon", "configure terminal", "no log commands")


def test_config_write_is_audit_logged_with_iso_timestamp(reverted_dist_lon):
    vtysh("dist-lon", "configure terminal", "log commands")
    vtysh("dist-lon", "configure terminal", "interface eth1", "ip ospf cost 100")
    log = compose("exec", "-T", "dist-lon", "cat", "/var/log/frr/frr.log").stdout
    assert any("ospf cost 100" in line and _iso_head(line) for line in log.splitlines()), (
        "no RFC3339-timestamped audit line for the config write"
    )
