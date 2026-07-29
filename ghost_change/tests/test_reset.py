"""The revert path returns the world to golden, alarm-free."""

from .conftest import (
    ENV_DIR,
    full_neighbors,
    inject_ghost_change,
    normalize,
    revert_ghost_change,
    vtysh,
    wait_until,
)


def test_revert_restores_golden_and_clears_problems(world):
    inject_ghost_change()
    wait_until(lambda: full_neighbors("agg-lon") < 2, 45, "fault never bit", interval=3)

    # revert_ghost_change also waits for adjacency and an empty problem list.
    revert_ghost_change()

    got = normalize(vtysh("dist-lon", "show running-config"))
    want = normalize((ENV_DIR / "golden" / "dist-lon.running-config").read_text())
    assert got == want
