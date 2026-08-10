import pytest

from .conftest import (
    ENV_DIR,
    FULL_COUNTS,
    ROUTERS,
    full_neighbor_counts,
    normalize,
    vtysh,
    wait_until,
)


def test_ospf_converges_within_90s(world):
    wait_until(lambda: full_neighbor_counts() == FULL_COUNTS, 90, "not converged")


@pytest.mark.parametrize("router", [pytest.param(r, id=r) for r in ROUTERS])
def test_running_config_matches_golden(world, router):
    got = vtysh(router, "show running-config")
    want = (ENV_DIR / "golden" / f"{router}.running-config").read_text()
    assert normalize(got) == normalize(want)
