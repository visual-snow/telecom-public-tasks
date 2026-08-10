"""Contract-suite harness for the Lean NOC environment.

Every test drives the world exactly as the agent would: commands run inside the
workstation container over the compose network. The compose project name is
namespaced by LEAN_NOC_ROLE so generator and critic stacks never collide.
"""

import base64
import importlib.util
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest

from incident_recovery.scorer import EXPECTED_FULL as FULL_COUNTS
from incident_recovery.scorer import ROUTERS, _count_full
from incident_recovery.solver import INCIDENT_EVENT_NAMES

ENV_DIR = Path(__file__).parents[1] / "environment"


def load_env_module(relpath: str):
    """Import a side-effect-free module from the environment tree by path."""
    path = ENV_DIR / relpath
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--runslow",
        action="store_true",
        default=False,
        help="Run slow tests",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    run_slow = config.getoption("--runslow") or os.environ.get("RUN_SLOW_TESTS", "").lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    skip_slow = pytest.mark.skip(reason="Need --runslow or RUN_SLOW_TESTS=1 to run")
    for item in items:
        if "slow" in item.keywords and not run_slow:
            item.add_marker(skip_slow)


def project() -> str:
    # Never default the role to gen: a defaulted role once pointed two agents
    # at the same live stack. Resolved lazily so collection works without the
    # variable; without it the docker contract suite skips instead of erroring.
    if "LEAN_NOC_ROLE" not in os.environ:
        pytest.skip("LEAN_NOC_ROLE unset; docker contract suite skipped")
    return f"lean-noc-{os.environ['LEAN_NOC_ROLE']}"


def compose(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    cmd = [
        "docker",
        "compose",
        "-p",
        project(),
        "-f",
        str(ENV_DIR / "compose.yaml"),
        *args,
    ]
    return subprocess.run(cmd, capture_output=True, text=True, check=check)


def ws(cmd: str, check: bool = True) -> subprocess.CompletedProcess:
    """Run a command exactly as the agent would: inside the workstation."""
    return compose("exec", "-T", "workstation", "bash", "-lc", cmd, check=check)


def vtysh(router: str, *cmds: str) -> str:
    flags = [flag for cmd in cmds for flag in ("-c", cmd)]
    return compose("exec", "-T", router, "vtysh", *flags).stdout


def normalize(config: str) -> str:
    """Strip volatile lines so running configs compare across boots."""
    lines = [
        line.rstrip()
        for line in config.splitlines()
        if line.strip()
        and not line.startswith("Building configuration")
        and not line.startswith("Current configuration")
        and not line.startswith("frr version")
    ]
    return "\n".join(lines)


@pytest.fixture(scope="session")
def world():
    # Always boot the full stack: partial (--no-deps) ups break on an
    # already-seeded world because re-upping a one-shot seeder makes it
    # early-exit before --wait first polls it.
    #
    # 600s, not 300s: glpi-db alone carries a 180s health start period for the
    # cold seed, and a cold `--build` runs before --wait even starts polling.
    # At 300s the fixture raised CalledProcessError and every dependent test
    # errored at setup, which reads as 51 broken tests rather than one slow boot.
    compose("up", "-d", "--build", "--wait", "--wait-timeout", "600")
    yield
    compose("down", "-v", "--remove-orphans")


def zbx(method: str, params: dict) -> Any:
    body = json.dumps({"jsonrpc": "2.0", "method": method, "params": params, "id": 1})
    r = ws(
        "source ~/creds.env && curl -s -H 'Content-Type: application/json' "
        f'-H "Authorization: Bearer $ZABBIX_TOKEN" -d \'{body}\' "$ZABBIX_URL"'
    )
    out = json.loads(r.stdout)
    assert "error" not in out, out
    return out["result"]


def glpi(path: str, accept: str = "application/json") -> Any:
    r = ws(
        "source ~/creds.env && "
        'SID=$(curl -s -H "Authorization: user_token $GLPI_USER_TOKEN" '
        '-H "App-Token: $GLPI_APP_TOKEN" "$GLPI_URL/initSession" '
        "| jq -r .session_token) && "
        f'curl -s -H "Session-Token: $SID" -H "App-Token: $GLPI_APP_TOKEN" '
        f'-H "Accept: {accept}" "$GLPI_URL/{path}"'
    )
    if accept == "application/json":
        return json.loads(r.stdout)
    return r.stdout


def full_neighbors(router: str) -> int:
    return _count_full(json.loads(vtysh(router, "show ip ospf neighbor json")))


def full_neighbor_counts() -> dict[str, int]:
    return {r: full_neighbors(r) for r in ROUTERS}


def probe(cmd: str) -> subprocess.CompletedProcess:
    """Run a data-plane probe as the agent would: ssh from the seat."""
    return ws(f'ssh data-network "{cmd}"', check=False)


def wait_until(predicate, timeout: float, message: str, interval: float = 5) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return
        time.sleep(interval)
    raise AssertionError(message)


@pytest.fixture(scope="session")
def converged(world):
    """End-to-end probes need the whole fabric Full, not just the agg span."""
    wait_until(lambda: full_neighbor_counts() == FULL_COUNTS, 90, "fabric never converged")


def inject_ghost_change() -> None:
    # Injecting into a not-yet-converged fabric makes drop assertions pass
    # vacuously; require a formed adjacency first.
    wait_until(lambda: full_neighbors("agg-lon") == 2, 90, "fabric never converged")
    compose("exec", "-T", "world-controller", "lean-world", "inject", "ghost-change")


def revert_ghost_change() -> None:
    """Leave the world clean for the next test: adjacency and incident alarms reset."""
    compose("exec", "-T", "world-controller", "lean-world", "revert", "ghost-change")
    wait_until(lambda: full_neighbors("agg-lon") == 2, 120, "adjacency did not re-form")
    # The syslog mismatch trigger recovers via 60s of log silence, so this
    # needs more headroom than the trap recoveries alone.
    wait_until(
        lambda: (
            not {
                problem["name"] for problem in zbx("problem.get", {"output": ["name"]})
            }.intersection(INCIDENT_EVENT_NAMES)
        ),
        240,
        "incident problems did not clear after revert",
        interval=10,
    )


MM = "$MM_URL/api/v4"


def mm_get(path: str):
    r = ws(f'source ~/creds.env && curl -sf -H "Authorization: Bearer $MM_TOKEN" "{MM}/{path}"')
    return json.loads(r.stdout)


def mm_post(path: str, payload: dict | list):
    blob = base64.b64encode(json.dumps(payload).encode()).decode()
    r = ws(
        f"source ~/creds.env && echo {blob} | base64 -d | "
        f'curl -sf -H "Authorization: Bearer $MM_TOKEN" -d @- "{MM}/{path}"'
    )
    return json.loads(r.stdout)


def war_room_id() -> str:
    return mm_get("teams/name/noc/channels/name/noc-war-room")["id"]


def post_as_agent(channel_id: str, text: str) -> str:
    return mm_post("posts", {"channel_id": channel_id, "message": text})["id"]


def posts_after(channel_id: str, post_id: str) -> list[str]:
    data = mm_get(f"channels/{channel_id}/posts?after={post_id}&per_page=60")
    return [data["posts"][pid]["message"] for pid in data["order"]]
