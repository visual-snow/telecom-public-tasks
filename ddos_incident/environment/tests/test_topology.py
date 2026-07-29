"""Docker-free validity gates for the topology.

These run with no booted stack: the compose file parses and wires the services the
DESIGN requires (ntopng shares the router netns, redis is gated by a healthcheck), the
world script(s) are valid POSIX shell, and the router's base nftables ruleset passes
``nft -c`` (offline, in a throwaway arm64 nftables container). They guard the static
shape of the stack before the docker-required suite boots it for real.
"""

from __future__ import annotations

import subprocess

import pytest
import yaml

from ddos_flow_mitigation_sandbox import config

TOPO = config.TOPOLOGY_DIR


def _spec() -> dict:
    return yaml.safe_load(config.COMPOSE_FILE.read_text())


def test_compose_parses_and_has_all_services() -> None:
    services = _spec()["services"]
    assert set(services) >= {
        config.ROUTER_SERVICE,
        config.NTOPNG_SERVICE,
        config.REDIS_SERVICE,
        config.VICTIM_SERVICE,
        config.ATTACKER_SERVICE,
        config.DEFAULT_SERVICE,
    }


def test_ntopng_shares_capture_netns() -> None:
    # ntopng captures the victim eth0 (both flow directions), so it shares the victim
    # netns; redis is colocated there so ntopng reaches it on 127.0.0.1.
    services = _spec()["services"]
    owner = f"service:{config.CAPTURE_OWNER_SERVICE}"
    assert services[config.NTOPNG_SERVICE]["network_mode"] == owner
    assert services[config.REDIS_SERVICE]["network_mode"] == owner


def test_redis_healthcheck_gates_ntopng() -> None:
    # UPSTREAM_FACTS: ntopng only retries cold redis ~11s then exits 1, so redis MUST
    # be healthy before ntopng starts.
    services = _spec()["services"]
    assert services[config.REDIS_SERVICE]["healthcheck"]
    cond = services[config.NTOPNG_SERVICE]["depends_on"][config.REDIS_SERVICE]["condition"]
    assert cond == "service_healthy"


def test_every_service_is_pinned_arm64() -> None:
    # amd64 segfaults under the laptop QEMU; every service is linux/arm64.
    for name, svc in _spec()["services"].items():
        assert svc.get("platform") == config.PLATFORM, name


@pytest.mark.parametrize(
    "world",
    list(config.WORLDS),
    ids=list(config.WORLDS),
)
def test_world_script_is_valid_sh(world: str) -> None:
    script = config.WORLDS_DIR / f"{world}.sh"
    result = subprocess.run(["sh", "-n", str(script)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.docker
def test_base_nft_ruleset_validates() -> None:
    # `nft -c -f` the router's base ruleset in a throwaway arm64 nft container. Marked
    # docker because it runs a container, though it boots no part of the real stack.
    # Privileged like the real router: `nft -c` evaluates `flush ruleset` against the
    # kernel netfilter tables, which needs NET_ADMIN even in check mode.
    result = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--platform",
            config.PLATFORM,
            "--cap-add",
            "NET_ADMIN",
            "-v",
            f"{config.ROUTER_DIR}:/r:ro",
            config.ROUTER_BASE,
            "sh",
            "-c",
            "apt-get update -qq && apt-get install -y -qq nftables >/dev/null 2>&1 "
            "&& nft -c -f /r/base.nft",
        ],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, result.stdout + result.stderr
