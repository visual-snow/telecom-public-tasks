"""The revert path clears the incident while retaining maintained background."""

from .conftest import (
    ENV_DIR,
    full_neighbors,
    inject_ghost_change,
    normalize,
    revert_ghost_change,
    vtysh,
    wait_until,
    zbx,
)

BACKGROUND_PROBLEM = "POP UPS battery capacity below target"


def test_revert_restores_golden_and_clears_only_incident_problems(world):
    inject_ghost_change()
    wait_until(lambda: full_neighbors("agg-lon") < 2, 45, "fault never bit", interval=3)

    # revert_ghost_change waits only for the four exact incident problems.
    revert_ghost_change()

    got = normalize(vtysh("dist-lon", "show running-config"))
    want = normalize((ENV_DIR / "golden" / "dist-lon.running-config").read_text())
    assert got == want
    assert [problem["name"] for problem in zbx("problem.get", {"output": ["name"]})] == [
        BACKGROUND_PROBLEM
    ]
