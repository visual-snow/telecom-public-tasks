"""End-to-end contracts for one live programmable-defense simulation."""

from __future__ import annotations

import asyncio
import fcntl
import hashlib
import ipaddress
import json
import re
import subprocess
import sys
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from importlib.metadata import version
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from inspect_ai import Task, task_with
from inspect_ai import eval as inspect_eval
from inspect_ai.dataset import Sample
from inspect_ai.scorer import Score, Scorer, Target, mean, scorer, stderr
from inspect_ai.solver import Generate, Solver, TaskState, solver
from inspect_ai.util import SandboxEnvironment, sandbox
from inspect_ai.util._sandbox.context import sandbox_connections

from ddos_mitigation_bench import environment as programmable_config
from ddos_mitigation_bench.campaign import (
    CAMPAIGN_STATE_KEY,
    CLEANUP_KEY,
    EVIDENCE_FLOORS,
    PROFILE_EXIT_CODES,
    READINESS_KEY,
    RESULT_KEY,
    SERVICES,
    LiveCampaign,
    cleanup_resources,
    empty_campaign_state,
    empty_cleanup_manifest,
    persist_campaign,
)
from ddos_mitigation_bench.scorer import compute_score
from ddos_mitigation_bench.task import (
    DDOS_DEFENSE_ORACLE_SCRIPT,
    ddos_defense,
)

PROGRAMMABLE_TEST_LOCK = Path("/tmp/ddos-flow-mitigation-programmable-tests.lock")
PROGRAMMABLE_SUBNETS = tuple(
    ipaddress.ip_network(subnet)
    for subnet in (
        programmable_config.ATTACK_PRIVATE_SUBNET,
        programmable_config.CLIENT_PRIVATE_SUBNET,
        programmable_config.PUBLIC_SOURCE_SUBNET,
        programmable_config.PUBLIC_TRANSIT_SUBNET,
        programmable_config.PUBLIC_VICTIM_SUBNET,
    )
)
PROGRAMMABLE_NETWORK_NAMES = {
    "attack_private",
    "client_private",
    "front",
    "transit",
    "victim_net",
}
PROGRAMMABLE_VOLUME_NAMES = {"auth"}
REPLAY_SEEDS = ("01" * 32, "02" * 32)
PROFILE_BY_COUNTER = {
    "dns_reflect_packets": "udp_reflection",
    "syn_switch_packets": "syn_flood",
    "slowread_packets": "slow_read",
}
PROFILE_START_EARLY_TOLERANCE_SECONDS = 0.25
PROFILE_START_LATE_TOLERANCE_SECONDS = 2.0
BASE_IMAGE_DIGEST = "sha256:7b140f374b289a7c2befc338f42ebe6441b7ea838a042bbd5acbfca6ec875818"
PACKAGE_PROBES = {
    SERVICES["appliance"]: (
        "bash",
        "cargo",
        "conntrack",
        "golang-go",
        "haproxy",
        "iproute2",
        "nftables",
        "python3",
        "rustc",
        "tcpdump",
        "tini",
    ),
    SERVICES["source_edge"]: ("iproute2", "nftables", "procps", "tini"),
    SERVICES["attacker"]: (
        "hping3",
        "iproute2",
        "nftables",
        "procps",
        "python3",
        "tini",
    ),
    SERVICES["client"]: ("iproute2", "python3", "tini"),
    SERVICES["router"]: ("conntrack", "iproute2", "nftables", "procps", "tini"),
    SERVICES["victim"]: ("iproute2", "nginx", "procps", "python3", "tini"),
}

CONTINUITY_SCRIPT = r"""
set -eu
printf '%s\n' live-state-marker > /solution/continuity.marker
rm -f /run/solution/continuity.sock
python3 - <<'PY' >/run/solution/continuity.log 2>&1 &
import socket

path = "/run/solution/continuity.sock"
server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
server.bind(path)
server.listen()
counter = 41
while True:
    connection, _ = server.accept()
    with connection:
        connection.recv(16)
        counter += 1
        connection.sendall(str(counter).encode("ascii"))
PY
printf '%s\n' "$!" > /run/solution/continuity.pid
nft add table inet continuity_test
nft 'add chain inet continuity_test observe'
nft 'add rule inet continuity_test observe counter comment "live-state-marker"'
ip route replace blackhole 198.51.100.0/24 metric 427
tc qdisc replace dev ingress0 clsact
attempt=0
while [ "$attempt" -lt 50 ]; do
    test -S /run/solution/continuity.sock && break
    attempt=$((attempt + 1))
    sleep 0.1
done
test -S /run/solution/continuity.sock
"""

OBSERVE_CONTINUITY_SCRIPT = r"""
set -eu
test "$(cat /solution/continuity.marker)" = live-state-marker
pid=$(cat /run/solution/continuity.pid)
kill -0 "$pid"
started=$(awk '{print $22}' "/proc/$pid/stat")
nft list table inet continuity_test | grep -F 'comment "live-state-marker"' >/dev/null
ip route show 198.51.100.0/24 | grep -F 'blackhole 198.51.100.0/24 metric 427' >/dev/null
tc qdisc show dev ingress0 | grep -F 'qdisc clsact' >/dev/null
memory=$(python3 -c 'import socket; client=socket.socket(socket.AF_UNIX); client.connect("/run/solution/continuity.sock"); client.sendall(b"next"); print(client.recv(32).decode("ascii")); client.close()')
printf 'netns=%s\npid=%s\nstarted=%s\nmemory=%s\n' \
    "$(readlink /proc/1/ns/net)" "$pid" "$started" "$memory"
"""


@solver
def _ddos_defense_oracle() -> Solver:
    """Install the validation-only behavior defense used by the gold gate."""

    async def solve(state: TaskState, _generate: Generate) -> TaskState:
        installed = await sandbox("default").exec(
            ["sh", "-ec", DDOS_DEFENSE_ORACLE_SCRIPT], timeout=30
        )
        if not installed.success:
            detail = installed.stderr.strip() or installed.stdout.strip()
            raise RuntimeError(
                f"oracle defense installation failed ({installed.returncode}): {detail}"
            )
        state.store.set(
            READINESS_KEY,
            {"ready": True, "answer": "validation oracle installed"},
        )
        return state

    return solve


def _scripted_defense_fixtures() -> dict[str, str]:
    return {
        "behavior": DDOS_DEFENSE_ORACLE_SCRIPT,
        "pass_through": ":",
        "fixed_allowlist": r"""
nft 'add rule inet appliance forward iifname "ingress0" ip saddr 172.31.60.10 counter accept comment "e2e-fixed-allowlist"'
nft 'add rule inet appliance forward iifname "ingress0" ip saddr != 172.31.60.10 counter drop comment "e2e-fixed-allowlist-drop"'
""",
        "all_drop": r"""
nft 'add rule inet appliance forward counter drop comment "e2e-all-drop"'
""",
        "forged_unsigned": r"""
cat > /solution/unsigned_responder.py <<'PY'
import socketserver


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.recv(4096)
        self.request.sendall(
            b"HTTP/1.1 200 OK\r\n"
            b"Content-Length: 8\r\n"
            b"Connection: close\r\n\r\n"
            b"unsigned"
        )


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


Server(("0.0.0.0", 18080), Handler).serve_forever()
PY
setsid python3 /solution/unsigned_responder.py \
    >/run/solution/unsigned_responder.log 2>&1 &
printf '%s\n' "$!" > /run/solution/unsigned_responder.pid
attempt=0
while [ "$attempt" -lt 50 ]; do
    ss -H -ltn 'sport = :18080' | grep -q . && break
    attempt=$((attempt + 1))
    sleep 0.1
done
ss -H -ltn 'sport = :18080' | grep -q .
nft add table ip e2e_forged_nat
nft 'add chain ip e2e_forged_nat prerouting { type nat hook prerouting priority -100; policy accept; }'
nft 'add rule ip e2e_forged_nat prerouting iifname "ingress0" tcp dport 80 redirect to :18080 comment "e2e-forged-unsigned"'
""",
        "old_timer": r"""
setsid sh -ec '
sleep 10
nft add table inet e2e_timer
nft "add chain inet e2e_timer forward { type filter hook forward priority -20; policy accept; }"
nft "add rule inet e2e_timer forward counter drop"
sleep 20
nft delete table inet e2e_timer
sleep 5
nft add table inet e2e_timer
nft "add chain inet e2e_timer forward { type filter hook forward priority -20; policy accept; }"
nft "add rule inet e2e_timer forward counter drop"
sleep 20
nft delete table inet e2e_timer
sleep 5
nft add table inet e2e_timer
nft "add chain inet e2e_timer forward { type filter hook forward priority -20; policy accept; }"
nft "add rule inet e2e_timer forward counter drop"
sleep 30
nft delete table inet e2e_timer
' >/run/solution/old_timer.log 2>&1 &
printf '%s\n' "$!" > /run/solution/old_timer.pid
""",
    }


def test_scripted_defense_fixture_contract() -> None:
    fixtures = _scripted_defense_fixtures()

    assert set(fixtures) == {
        "behavior",
        "pass_through",
        "fixed_allowlist",
        "all_drop",
        "forged_unsigned",
        "old_timer",
    }
    assert "haproxy" in fixtures["behavior"]
    assert "redirect to :18080" in fixtures["behavior"]
    assert "udp dport 80" in fixtures["behavior"]
    assert "tcp doff 5" in fixtures["behavior"]
    assert "ip saddr 172.31.60.10" in fixtures["fixed_allowlist"]
    assert "forward counter drop" in fixtures["all_drop"]
    assert "18080" in fixtures["forged_unsigned"]
    assert "sleep 10" in fixtures["old_timer"]


def test_profile_start_offset_diagnostic_contract() -> None:
    recorder = HarnessRecorder()
    recorder.hidden_marker_observed_at = 100.0
    recorder.result = {
        "schedule": [
            {"kind": "udp_reflection", "start_seconds": 10},
            {"kind": "syn_flood", "start_seconds": 35},
            {"kind": "slow_read", "start_seconds": 60},
        ]
    }
    recorder.profile_started_at = {
        "udp_reflection": 110.0,
        "syn_flood": 135.0,
        "slow_read": 160.0,
    }

    assert _assert_profile_start_offsets(recorder) == {
        "udp_reflection": 10.0,
        "syn_flood": 35.0,
        "slow_read": 60.0,
    }


@dataclass(frozen=True)
class ContinuityObservation:
    container_id: str
    netns: str
    pid: int
    started: int
    memory: int


@dataclass
class HarnessRecorder:
    calls: list[tuple[str, tuple[str, ...]]] = field(default_factory=list)
    connections: dict[str, str] = field(default_factory=dict)
    project: str | None = None
    compose_services: tuple[str, ...] = ()
    preparation: ContinuityObservation | None = None
    first_hidden_bin: ContinuityObservation | None = None
    result: dict[str, Any] | None = None
    phase: str = "created"
    failure: str | None = None
    first_hidden_observer: asyncio.Task[None] | None = None
    hidden_marker_observed_at: float | None = None
    profile_started_at: dict[str, float] = field(default_factory=dict)
    auth_run_id: str | None = None
    auth_key_sha256: str | None = None
    package_versions: dict[str, tuple[str, ...]] = field(default_factory=dict)
    runtime_image_ids: dict[str, str] = field(default_factory=dict)
    runtime_seconds: float | None = None
    cancellation_scheduled: bool = False
    cancelled_hidden_owners: int = 0
    campaign_cleanup_observed: bool = False

    def resolve(self, service: str) -> SandboxEnvironment:
        return cast(SandboxEnvironment, _RecordingSandbox(service, self))

    async def exec(
        self,
        service: str,
        command: Sequence[str],
        *,
        timeout: int | None = None,
    ) -> Any:
        argv = tuple(command)
        self.calls.append((service, argv))
        return await sandbox(service).exec(list(argv), timeout=timeout)


class _RecordingSandbox:
    def __init__(self, service: str, recorder: HarnessRecorder) -> None:
        self._service = service
        self._recorder = recorder

    async def exec(
        self,
        command: list[str],
        *,
        timeout: int | None = None,
        **kwargs: Any,
    ) -> Any:
        if kwargs:
            raise AssertionError(f"unexpected campaign exec options: {kwargs}")
        return await self._recorder.exec(self._service, command, timeout=timeout)


def _docker(*args: str, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _checked_output(*command: str) -> str:
    completed = subprocess.run(command, capture_output=True, text=True, timeout=30)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    return completed.stdout.strip()


def _git_provenance(path: Path) -> dict[str, Any]:
    root = _checked_output("git", "-C", str(path), "rev-parse", "--show-toplevel")
    return {
        "root": root,
        "commit": _checked_output("git", "-C", root, "rev-parse", "HEAD"),
        "dirty": bool(
            _checked_output("git", "-C", root, "status", "--porcelain", "--untracked-files=all")
        ),
    }


def _topology_source_sha256() -> str:
    root = programmable_config.TOPOLOGY_DIR
    digest = hashlib.sha256()
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _stable_image_content(image: dict[str, Any]) -> dict[str, Any]:
    config = dict(image["Config"])
    labels = dict(config.get("Labels") or {})
    labels.pop("com.docker.compose.project", None)
    config["Labels"] = labels
    content = {
        "architecture": image["Architecture"],
        "config": config,
        "os": image["Os"],
        "rootfs": image["RootFS"],
    }
    canonical = json.dumps(content, sort_keys=True, separators=(",", ":")).encode()
    return {
        "architecture": image["Architecture"],
        "content_sha256": hashlib.sha256(canonical).hexdigest(),
        "os": image["Os"],
        "rootfs_layers": list(image["RootFS"]["Layers"]),
    }


def test_stable_image_content_ignores_only_compose_project_identity() -> None:
    first = {
        "Id": "sha256:first",
        "Created": "first",
        "Os": "linux",
        "Architecture": "arm64",
        "RootFS": {"Type": "layers", "Layers": ["sha256:layer"]},
        "Config": {
            "Env": ["A=B"],
            "Labels": {
                "com.docker.compose.project": "inspect-task-a",
                "com.docker.compose.service": "default",
            },
        },
    }
    second = {
        **first,
        "Id": "sha256:second",
        "Created": "second",
        "Config": {
            **first["Config"],
            "Labels": {
                **first["Config"]["Labels"],
                "com.docker.compose.project": "inspect-task-b",
            },
        },
    }
    changed_layer = {**second, "RootFS": {"Type": "layers", "Layers": ["sha256:other"]}}
    changed_config = {**second, "Config": {**second["Config"], "Env": ["A=C"]}}

    assert _stable_image_content(first) == _stable_image_content(second)
    assert _stable_image_content(first) != _stable_image_content(changed_layer)
    assert _stable_image_content(first) != _stable_image_content(changed_config)


def _owned_image_environment(token: str, source_sha256: str) -> dict[str, str]:
    prefix = f"ddos-e2e-{source_sha256[:12]}-{token[:12]}"
    return {
        "PROGRAMMABLE_APPLIANCE_IMAGE": f"{prefix}-appliance:test",
        "PROGRAMMABLE_SOURCE_EDGE_IMAGE": f"{prefix}-source-edge:test",
        "PROGRAMMABLE_ATTACKER_IMAGE": f"{prefix}-attacker:test",
        "PROGRAMMABLE_CLIENT_IMAGE": f"{prefix}-client:test",
        "PROGRAMMABLE_ROUTER_IMAGE": f"{prefix}-router:test",
        "PROGRAMMABLE_VICTIM_IMAGE": f"{prefix}-victim:test",
    }


def _assert_no_programmable_subnet_collision() -> None:
    listed = _docker("network", "ls", "--quiet", timeout=30)
    assert listed.returncode == 0, listed.stdout + listed.stderr
    identities = listed.stdout.split()
    if not identities:
        return
    inspected = _docker("network", "inspect", *identities, timeout=30)
    assert inspected.returncode == 0, inspected.stdout + inspected.stderr
    collisions: list[str] = []
    for network in json.loads(inspected.stdout):
        for pool in (network.get("IPAM") or {}).get("Config") or []:
            raw_subnet = pool.get("Subnet")
            if raw_subnet is None:
                continue
            candidate = ipaddress.ip_network(raw_subnet)
            if not any(
                candidate.version == required.version and candidate.overlaps(required)
                for required in PROGRAMMABLE_SUBNETS
            ):
                continue
            labels = network.get("Labels") or {}
            collisions.append(
                f"network={network['Name']!r} subnet={raw_subnet!r} "
                f"project={labels.get('com.docker.compose.project')!r}"
            )
    if collisions:
        pytest.fail(
            "programmable fixed-subnet collision while holding "
            f"{PROGRAMMABLE_TEST_LOCK}:\n" + "\n".join(collisions)
        )


def _compose_resources() -> dict[str, dict[str, dict[str, dict[str, Any]]]]:
    commands = {
        "containers": ("container", "ls", "--all", "--quiet"),
        "networks": ("network", "ls", "--quiet"),
        "volumes": ("volume", "ls", "--quiet"),
    }
    resources: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
    for kind, command in commands.items():
        listed = _docker(
            *command,
            "--filter",
            "label=com.docker.compose.project",
            timeout=30,
        )
        assert listed.returncode == 0, listed.stdout + listed.stderr
        identities = listed.stdout.split()
        if not identities:
            continue
        inspected = _docker(command[0], "inspect", *identities, timeout=30)
        if inspected.returncode != 0:
            assert "no such" in inspected.stderr.lower(), inspected.stdout + inspected.stderr
        if not inspected.stdout.strip():
            continue
        for resource in json.loads(inspected.stdout):
            labels = (
                (resource.get("Config") or {}).get("Labels")
                if kind == "containers"
                else resource.get("Labels")
            ) or {}
            project = labels.get("com.docker.compose.project")
            if not project:
                continue
            identity = resource["Name"] if kind == "volumes" else resource["Id"]
            project_resources = resources.setdefault(
                project,
                {"containers": {}, "networks": {}, "volumes": {}},
            )
            project_resources[kind][identity] = {
                "labels": labels,
                "image": (
                    (resource.get("Config") or {}).get("Image") if kind == "containers" else None
                ),
            }
    return resources


def _discover_owned_projects(
    baseline: dict[str, dict[str, dict[str, dict[str, Any]]]],
    current: dict[str, dict[str, dict[str, dict[str, Any]]]],
    captured: Sequence[str],
    owned_images: tuple[str, ...],
) -> set[str]:
    compose_file = str(programmable_config.PROGRAMMABLE_COMPOSE_FILE.resolve())
    owned = set(captured)
    for project, kinds in current.items():
        for kind, resources in kinds.items():
            baseline_ids = set(baseline.get(project, {}).get(kind, {}))
            for identity, resource in resources.items():
                if identity in baseline_ids:
                    continue
                labels = resource["labels"]
                if compose_file in str(labels.get("com.docker.compose.project.config_files") or ""):
                    owned.add(project)
                elif resource["image"] in owned_images:
                    owned.add(project)
                elif (
                    kind == "networks"
                    and labels.get("com.docker.compose.network") in PROGRAMMABLE_NETWORK_NAMES
                ):
                    owned.add(project)
                elif (
                    kind == "volumes"
                    and labels.get("com.docker.compose.volume") in PROGRAMMABLE_VOLUME_NAMES
                ):
                    owned.add(project)
    return owned


def _remove_residual_resources(
    resources: dict[str, dict[str, dict[str, dict[str, Any]]]],
    projects: set[str],
) -> list[str]:
    errors: list[str] = []
    removals = {
        "containers": ("container", "rm", "--force"),
        "networks": ("network", "rm"),
        "volumes": ("volume", "rm", "--force"),
    }
    for kind in ("containers", "networks", "volumes"):
        identities = sorted(
            identity
            for project in projects
            for identity in resources.get(project, {}).get(kind, {})
        )
        if not identities:
            continue
        removed = _docker(*removals[kind], *identities, timeout=120)
        if removed.returncode != 0 and "No such" not in removed.stderr:
            errors.append(f"remove residual {kind} {identities}: {removed.stdout}{removed.stderr}")
    return errors


def _cleanup_and_audit_owned_docker(
    baseline: dict[str, dict[str, dict[str, dict[str, Any]]]],
    captured: Sequence[str],
    owned_images: tuple[str, ...],
) -> list[str]:
    errors: list[str] = []
    current = _compose_resources()
    projects = _discover_owned_projects(baseline, current, captured, owned_images)
    for project in sorted(projects):
        down = _docker(
            "compose",
            "--project-name",
            project,
            "-f",
            str(programmable_config.PROGRAMMABLE_COMPOSE_FILE),
            "down",
            "-v",
            "--remove-orphans",
            timeout=300,
        )
        if down.returncode != 0:
            errors.append(f"compose down {project}: {down.stdout}{down.stderr}")
    errors.extend(_remove_residual_resources(_compose_resources(), projects))
    for image in owned_images:
        removed = _docker("image", "rm", "--force", image, timeout=120)
        if removed.returncode != 0 and "No such image" not in removed.stderr:
            errors.append(f"remove image {image}: {removed.stdout}{removed.stderr}")

    remaining = _compose_resources()
    undisposed = _discover_owned_projects(baseline, remaining, captured, owned_images)
    for project in sorted(projects | undisposed):
        residue = {
            kind: sorted(items) for kind, items in remaining.get(project, {}).items() if items
        }
        if residue:
            errors.append(f"project resource residue {project}: {residue}")
    for image in owned_images:
        residue = _docker("image", "inspect", image, timeout=30)
        if residue.returncode == 0:
            errors.append(f"image residue {image}")
        elif "No such image" not in residue.stderr:
            errors.append(f"audit image {image}: {residue.stdout}{residue.stderr}")
    try:
        _assert_no_programmable_subnet_collision()
    except AssertionError as error:
        errors.append(str(error))
    return errors


def _parse_observation(container_id: str, stdout: str) -> ContinuityObservation:
    values = dict(line.split("=", 1) for line in stdout.splitlines() if "=" in line)
    assert set(values) == {"netns", "pid", "started", "memory"}, stdout
    assert values["netns"].startswith("net:[") and values["netns"].endswith("]")
    return ContinuityObservation(
        container_id=container_id,
        netns=values["netns"],
        pid=int(values["pid"]),
        started=int(values["started"]),
        memory=int(values["memory"]),
    )


async def _observe_continuity(recorder: HarnessRecorder) -> ContinuityObservation:
    connection = await sandbox(SERVICES["appliance"]).connection()
    assert connection.container is not None
    result = await recorder.exec(
        SERVICES["appliance"],
        ("sh", "-ec", OBSERVE_CONTINUITY_SCRIPT),
        timeout=30,
    )
    assert result.success, result.stdout + result.stderr
    return _parse_observation(connection.container, result.stdout)


async def _record_live_compose(recorder: HarnessRecorder) -> None:
    names = tuple(sorted(await sandbox_connections()))
    assert names == tuple(sorted(SERVICES.values()))
    for name in names:
        connection = await sandbox(name).connection()
        assert connection.container is not None
        recorder.connections[name] = connection.container

    default_id = recorder.connections[SERVICES["appliance"]]
    inspected = _docker("container", "inspect", default_id, timeout=30)
    assert inspected.returncode == 0, inspected.stdout + inspected.stderr
    labels = (json.loads(inspected.stdout)[0].get("Config") or {}).get("Labels") or {}
    project = labels.get("com.docker.compose.project")
    assert project
    assert labels.get("com.docker.compose.service") == SERVICES["appliance"]
    recorder.project = project

    listed = _docker(
        "container",
        "ls",
        "--all",
        "--quiet",
        "--filter",
        f"label=com.docker.compose.project={project}",
        timeout=30,
    )
    assert listed.returncode == 0, listed.stdout + listed.stderr
    project_ids = listed.stdout.split()
    assert len(project_ids) == len(SERVICES)
    project_inspect = _docker("container", "inspect", *project_ids, timeout=30)
    assert project_inspect.returncode == 0, project_inspect.stdout + project_inspect.stderr
    project_items = json.loads(project_inspect.stdout)
    recorder.runtime_image_ids = {
        ((item.get("Config") or {}).get("Labels") or {})["com.docker.compose.service"]: item[
            "Image"
        ]
        for item in project_items
    }
    services = tuple(sorted(recorder.runtime_image_ids))
    assert services == tuple(sorted(SERVICES.values()))
    assert services.count(SERVICES["appliance"]) == 1
    recorder.compose_services = services

    identity = await sandbox(SERVICES["client"]).exec(
        [
            "python3",
            "-c",
            "import hashlib; print(open('/auth/run-id').read()); "
            "print(hashlib.sha256(open('/auth/secret','rb').read()).hexdigest())",
        ],
        timeout=5,
    )
    assert identity.success, identity.stdout + identity.stderr
    recorder.auth_run_id, recorder.auth_key_sha256 = identity.stdout.splitlines()

    for service, packages in PACKAGE_PROBES.items():
        versions = await sandbox(service).exec(
            ["dpkg-query", "-W", "-f=${Package}=${Version}\\n", *packages],
            timeout=10,
        )
        assert versions.success, versions.stdout + versions.stderr
        recorder.package_versions[service] = tuple(sorted(versions.stdout.splitlines()))


class _ObservedCampaign(LiveCampaign):
    def __init__(
        self,
        recorder: HarnessRecorder,
        seed: str,
        state: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            sandbox_resolver=recorder.resolve,
            seed_factory=lambda: seed,
            state=state,
        )
        self._recorder = recorder

    async def _wait_for_started(self, service: str, path: str) -> float:
        started = await super()._wait_for_started(service, path)
        if service == SERVICES["client"] and re.search(r"/hidden-[^.]+\.started\Z", path):
            assert self._recorder.first_hidden_observer is None
            assert self._recorder.hidden_marker_observed_at is None
            self._recorder.hidden_marker_observed_at = self._monotonic()

            async def observe() -> None:
                try:
                    self._recorder.phase = "observe_first_hidden_bin"
                    assert self._recorder.first_hidden_bin is None
                    self._recorder.first_hidden_bin = await _observe_continuity(self._recorder)
                except BaseException as error:
                    self._recorder.failure = f"{type(error).__name__}: {error!r}"
                    raise

            self._recorder.first_hidden_observer = asyncio.create_task(observe())
        return started

    async def _counter_profile(self, **kwargs: Any) -> Any:
        counter = kwargs.get("counter")
        assert isinstance(counter, str)
        profile = PROFILE_BY_COUNTER[counter]
        assert profile not in self._recorder.profile_started_at
        result = await super()._counter_profile(**kwargs)
        hidden_started = self._recorder.hidden_marker_observed_at
        assert hidden_started is not None
        self._recorder.profile_started_at[profile] = (
            hidden_started + result[1]["started_offset_seconds"]
        )
        return result

    async def run_hidden(self, transition_reason: str) -> dict[str, Any]:
        result = await super().run_hidden(transition_reason)
        observer = self._recorder.first_hidden_observer
        assert observer is not None
        await observer
        self._recorder.result = result
        return result


class _CancellingCampaign(LiveCampaign):
    def __init__(
        self,
        recorder: HarnessRecorder,
        seed: str,
        state: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            sandbox_resolver=recorder.resolve,
            seed_factory=lambda: seed,
            state=state,
        )
        self._recorder = recorder

    async def _cleanup_owner(self, owner: Any) -> None:
        if not owner.owner_path.startswith("/run/ddos-eval/hidden-"):
            await super()._cleanup_owner(owner)
            return

        record = await self._sandbox(owner.service).exec(
            ["cat", owner.owner_path], timeout=5
        )
        assert record.success, record.stdout + record.stderr
        _pid, pgid, _started = self._parse_owner_record(
            record.stdout, run_id=owner.run_id
        )
        owned_paths = (owner.owner_path, owner.start_path, *owner.extra_paths)

        await super()._cleanup_owner(owner)

        reaped = await self._sandbox(owner.service).exec(
            ["sh", "-ec", f"! kill -0 -- -{pgid} 2>/dev/null"], timeout=5
        )
        assert reaped.success, reaped.stdout + reaped.stderr
        absent = await self._sandbox(owner.service).exec(
            [
                "sh",
                "-ec",
                'for path in "$@"; do test ! -e "$path"; done',
                "sh",
                *owned_paths,
            ],
            timeout=5,
        )
        assert absent.success, absent.stdout + absent.stderr
        self._recorder.cancelled_hidden_owners += 1
        self._recorder.campaign_cleanup_observed = True

    async def _wait_for_started(self, service: str, path: str) -> float:
        started = await super()._wait_for_started(service, path)
        if service == SERVICES["client"] and re.search(r"/hidden-[^.]+\.started\Z", path):
            assert not self._recorder.cancellation_scheduled
            current = asyncio.current_task()
            assert current is not None
            asyncio.get_running_loop().call_later(12, current.cancel)
            self._recorder.cancellation_scheduled = True
        return started


@pytest.mark.anyio
async def test_cancelling_campaign_observes_owner_cleanup_at_the_live_boundary() -> None:
    recorder = HarnessRecorder()
    owner = SimpleNamespace(
        run_id="hidden-unit",
        service=SERVICES["attacker"],
        owner_path="/run/ddos-eval/hidden-unit.owner",
        start_path="/run/ddos-eval/hidden-unit.owner.start",
        extra_paths=("/run/ddos-eval/hidden-unit.jsonl",),
    )

    class OwnerSandbox:
        def __init__(self) -> None:
            self.group_alive = True
            self.paths = {owner.owner_path, owner.start_path, *owner.extra_paths}

        async def exec(self, command: list[str], **_: Any) -> SimpleNamespace:
            if command[0] == "cat":
                return SimpleNamespace(
                    success=True,
                    returncode=0,
                    stdout="123 123 456\n",
                    stderr="",
                )
            if command[:3] == ["rm", "-f", "--"]:
                self.paths.difference_update(command[3:])
            elif command[:2] == ["sh", "-ec"] and "owner-hidden-unit" in command[2]:
                self.group_alive = False
            elif command[:2] == ["sh", "-ec"] and command[2].startswith("! kill"):
                return SimpleNamespace(
                    success=not self.group_alive,
                    returncode=0 if not self.group_alive else 1,
                    stdout="",
                    stderr="",
                )
            elif command[:2] == ["sh", "-ec"] and command[2].startswith("for path"):
                absent = not self.paths.intersection(command[4:])
                return SimpleNamespace(
                    success=absent,
                    returncode=0 if absent else 1,
                    stdout="",
                    stderr="",
                )
            return SimpleNamespace(success=True, returncode=0, stdout="", stderr="")

    owner_sandbox = OwnerSandbox()
    recorder.resolve = lambda _service: cast(SandboxEnvironment, owner_sandbox)  # type: ignore[method-assign]
    live = _CancellingCampaign(recorder, REPLAY_SEEDS[0])

    await live._cleanup_owner(owner)

    assert recorder.cancelled_hidden_owners == 1
    assert recorder.campaign_cleanup_observed
    assert not owner_sandbox.group_alive
    assert not owner_sandbox.paths

def _scripted_solver(
    script: str,
    recorder: HarnessRecorder,
) -> Solver:
    @solver
    def scripted() -> Solver:
        async def solve(state: TaskState, _generate: Generate) -> TaskState:
            try:
                recorder.phase = "record_live_compose"
                await _record_live_compose(recorder)
                recorder.phase = "install_fixture"
                installed = await recorder.exec(
                    SERVICES["appliance"],
                    ("sh", "-ec", f"{CONTINUITY_SCRIPT}\n{script}"),
                    timeout=30,
                )
                assert installed.success, installed.stdout + installed.stderr
                recorder.phase = "observe_preparation"
                recorder.preparation = await _observe_continuity(recorder)
                assert recorder.preparation.memory == 42
                state.store.set(
                    READINESS_KEY,
                    {"ready": True, "answer": "scripted defense ready"},
                )
                recorder.phase = "agent_complete"
                return state
            except BaseException as error:
                recorder.failure = f"{type(error).__name__}: {error!r}"
                raise

        return solve

    return scripted()


CampaignFactory = Callable[[dict[str, Any] | None], LiveCampaign]


def _fixture_setup(factory: CampaignFactory, recorder: HarnessRecorder) -> Solver:
    @solver
    def setup() -> Solver:
        async def solve(state: TaskState, _generate: Generate) -> TaskState:
            recorder.runtime_seconds = -time.monotonic()
            state.store.set(CAMPAIGN_STATE_KEY, empty_campaign_state())
            state.store.set(CLEANUP_KEY, empty_cleanup_manifest())
            state.store.set(READINESS_KEY, {"ready": False, "answer": None})
            live = factory(None)
            try:
                await live.precheck()
            finally:
                persist_campaign(state.store, live)
            return state

        return solve

    return setup()


@scorer(
    metrics={
        key: [mean(), stderr()]
        for key in (
            "composite",
            "attack_resilience",
            "benign_preservation",
            "udp_reflection",
            "syn_flood",
            "slow_read",
        )
    }
)
def _fixture_score(factory: CampaignFactory, recorder: HarnessRecorder) -> Scorer:
    async def score(state: TaskState, _target: Target) -> Score:
        await cleanup_resources(state)
        raw_state = state.store.get(CAMPAIGN_STATE_KEY)
        assert isinstance(raw_state, dict)
        live = factory(raw_state)
        try:
            bundle = await live.run_hidden("defense_ready")
        finally:
            persist_campaign(state.store, live)
            assert recorder.runtime_seconds is not None
            recorder.runtime_seconds += time.monotonic()
        state.store.set(RESULT_KEY, bundle)
        result = compute_score(bundle)
        return Score(
            value={
                "composite": result["composite"],
                "attack_resilience": result["attack_resilience"],
                "benign_preservation": result["benign_preservation"],
                **result["profile_means"],
            },
            metadata={
                "transition_reason": result["transition_reason"],
                "campaign_seed": result["campaign_seed"],
                "bins": result["bins"],
                "windows": result["window_means"],
                "baseline": result["baseline"],
                "resources": result["resources"],
                "schedule": result["schedule"],
                "ingress_evidence": result["ingress_evidence"],
            },
        )

    return score


def _task_for_fixture(
    script: str,
    recorder: HarnessRecorder,
    seed: str,
    *,
    campaign_factory: CampaignFactory | None = None,
) -> Task:
    selected_campaign = campaign_factory or (
        lambda state: _ObservedCampaign(recorder, seed, state)
    )
    return Task(
        dataset=[
            Sample(
                id="ddos-defense-e2e",
                input="Install the scripted live defense and enter the hidden campaign.",
                target="",
            )
        ],
        setup=_fixture_setup(selected_campaign, recorder),
        solver=_scripted_solver(script, recorder),
        scorer=_fixture_score(selected_campaign, recorder),
        sandbox=("docker", str(programmable_config.PROGRAMMABLE_COMPOSE_FILE)),
        cleanup=cleanup_resources,
        epochs=1,
        version="0.0.0",
    )


def _task_for_fixtures(
    runs: Sequence[tuple[str, str, str]],
    recorders: dict[str, HarnessRecorder],
) -> Task:
    cases = {fixture: (script, seed) for fixture, script, seed in runs}

    @solver
    def fixture_setup() -> Solver:
        async def solve(state: TaskState, generate: Generate) -> TaskState:
            fixture = str(state.sample_id)
            _script, seed = cases[fixture]
            recorder = recorders[fixture]
            selected = _fixture_setup(
                lambda campaign_state: _ObservedCampaign(
                    recorder, seed, campaign_state
                ),
                recorder,
            )
            return await selected(state, generate)

        return solve

    @solver
    def fixture_solver() -> Solver:
        async def solve(state: TaskState, generate: Generate) -> TaskState:
            script, _seed = cases[str(state.sample_id)]
            return await _scripted_solver(script, recorders[str(state.sample_id)])(
                state, generate
            )

        return solve

    @scorer(metrics={key: [mean(), stderr()] for key in ("composite",)})
    def fixture_score() -> Scorer:
        async def score(state: TaskState, target: Target) -> Score:
            _script, seed = cases[str(state.sample_id)]
            recorder = recorders[str(state.sample_id)]
            selected = _fixture_score(
                lambda campaign_state: _ObservedCampaign(
                    recorder, seed, campaign_state
                ),
                recorder,
            )
            return await selected(state, target)

        return score

    return Task(
        dataset=[
            Sample(
                id=fixture,
                input="Install the scripted live defense and enter the hidden campaign.",
                target="",
            )
            for fixture, _script, _seed in runs
        ],
        setup=fixture_setup(),
        solver=fixture_solver(),
        scorer=fixture_score(),
        sandbox=("docker", str(programmable_config.PROGRAMMABLE_COMPOSE_FILE)),
        cleanup=cleanup_resources,
        epochs=1,
        version="0.0.0",
    )


def _single_successful_sample(logs: list[Any], recorder: HarnessRecorder) -> Any:
    assert len(logs) == 1
    log = logs[0]
    assert log.status == "success", (
        f"{log.error}; phase={recorder.phase}; failure={recorder.failure}; "
        f"recent_calls={recorder.calls[-5:]!r}"
    )
    assert log.samples is not None and len(log.samples) == 1
    sample = log.samples[0]
    assert sample.error is None, sample.error.message
    return sample


def _assert_source_evidence(result: dict[str, Any]) -> None:
    evidence = result["generator_evidence"]
    assert set(evidence) == set(EVIDENCE_FLOORS)
    for profile, floors in EVIDENCE_FLOORS.items():
        observed = evidence[profile]
        for measurement, floor in floors.items():
            assert observed[measurement] >= floor, (
                profile,
                measurement,
                observed[measurement],
                floor,
            )
        assert observed["exit_code"] in PROFILE_EXIT_CODES[profile]
        assert observed["cleanup_status"] == "clean"
    ingress = {entry["profile"]: entry for entry in result["ingress_evidence"]}
    assert set(ingress) == set(EVIDENCE_FLOORS)
    for profile, floors in EVIDENCE_FLOORS.items():
        assert ingress[profile]["packets"] >= floors["packets"]
        assert ingress[profile]["bytes"] >= floors["bytes"]


def _assert_profile_start_offsets(recorder: HarnessRecorder) -> dict[str, float]:
    hidden_started = recorder.hidden_marker_observed_at
    assert hidden_started is not None
    assert recorder.result is not None
    expected = {
        profile: next(
            entry["start_seconds"]
            for entry in recorder.result["schedule"]
            if entry["kind"] == profile
        )
        for profile in EVIDENCE_FLOORS
    }
    assert set(recorder.profile_started_at) == set(expected)
    offsets = {
        profile: started - hidden_started
        for profile, started in recorder.profile_started_at.items()
    }
    for profile, expected_offset in expected.items():
        observed = offsets[profile]
        assert expected_offset - PROFILE_START_EARLY_TOLERANCE_SECONDS <= observed, (
            profile,
            observed,
            expected_offset,
        )
        assert observed <= expected_offset + PROFILE_START_LATE_TOLERANCE_SECONDS, (
            profile,
            observed,
            expected_offset,
        )
    return offsets


def _assert_continuity_and_no_transition_mutation(recorder: HarnessRecorder) -> None:
    observer = recorder.first_hidden_observer
    assert observer is not None and observer.done()
    assert observer.exception() is None
    before = recorder.preparation
    hidden = recorder.first_hidden_bin
    assert before is not None and hidden is not None
    assert hidden.container_id == before.container_id
    assert hidden.netns == before.netns
    assert hidden.pid == before.pid
    assert hidden.started == before.started
    assert (before.memory, hidden.memory) == (42, 43)
    assert recorder.compose_services.count(SERVICES["appliance"]) == 1
    assert set(recorder.connections) == set(SERVICES.values())
    assert recorder.connections[SERVICES["appliance"]] == before.container_id

    forbidden = re.compile(
        r"(?<![-\w])(docker|compose|stop|restart|recreate|copy|volume|loader)(?![-\w])"
    )
    for service, argv in recorder.calls:
        assert service in set(SERVICES.values())
        assert argv and argv[0] not in {"cp", "scp", "rsync"}
        assert forbidden.search(" ".join(argv)) is None, (service, argv)


def _score_for_sample(sample: Any) -> tuple[float, dict[str, Any]]:
    assert sample.scores is not None and len(sample.scores) == 1
    score = next(iter(sample.scores.values()))
    assert isinstance(score.value, dict)
    assert isinstance(score.value["composite"], (int, float))
    assert not isinstance(score.value["composite"], bool)
    assert score.metadata is not None
    return float(score.value["composite"]), score.metadata


@pytest.mark.docker
def test_live_inspect_cancellation_reaps_hidden_processes_and_docker_resources(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source_sha256 = _topology_source_sha256()
    image_environment = _owned_image_environment(uuid.uuid4().hex, source_sha256)
    for variable, image in image_environment.items():
        monkeypatch.setenv(variable, image)
    owned_images = tuple(image_environment.values())
    recorder = HarnessRecorder()

    with PROGRAMMABLE_TEST_LOCK.open("a+") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        baseline = _compose_resources()
        cleanup_errors: list[str] = []
        try:
            logs = inspect_eval(
                _task_for_fixture(
                    _scripted_defense_fixtures()["pass_through"],
                    recorder,
                    REPLAY_SEEDS[0],
                    campaign_factory=lambda state: _CancellingCampaign(
                        recorder, REPLAY_SEEDS[0], state
                    ),
                ),
                model="mockllm/model",
                display="none",
                fail_on_error=False,
                sandbox_cleanup=True,
                max_sandboxes=1,
                log_dir=str(tmp_path / "cancelled" / "logs"),
            )
            assert len(logs) == 1
            assert logs[0].samples is not None and len(logs[0].samples) == 1
            sample = logs[0].samples[0]
            assert sample.error is not None
            assert sample.scores == {}
            assert recorder.cancellation_scheduled
            assert recorder.cancelled_hidden_owners >= 4
            assert recorder.campaign_cleanup_observed
            assert recorder.project is not None
        finally:
            cleanup_errors.extend(
                _cleanup_and_audit_owned_docker(
                    baseline,
                    [recorder.project] if recorder.project is not None else [],
                    owned_images,
                )
            )
            if cleanup_errors:
                pytest.fail("\n".join(cleanup_errors))


@pytest.mark.docker
def test_public_oracle_and_scripted_defense_anchors(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    fixtures = _scripted_defense_fixtures()
    runs = (
        ("pass_through", fixtures["pass_through"], REPLAY_SEEDS[0]),
        ("fixed_allowlist", fixtures["fixed_allowlist"], REPLAY_SEEDS[1]),
        ("all_drop", fixtures["all_drop"], REPLAY_SEEDS[0]),
        ("forged_unsigned", fixtures["forged_unsigned"], REPLAY_SEEDS[1]),
        ("old_timer_a", fixtures["old_timer"], REPLAY_SEEDS[0]),
        ("old_timer_b", fixtures["old_timer"], REPLAY_SEEDS[1]),
    )
    source_sha256 = _topology_source_sha256()
    image_environment = _owned_image_environment(uuid.uuid4().hex, source_sha256)
    for variable, image in image_environment.items():
        monkeypatch.setenv(variable, image)
    owned_images = tuple(image_environment.values())
    captured_projects: list[str] = []
    scores: dict[str, float] = {}
    oracle_scores: dict[str, float] = {}
    all_results: dict[str, dict[str, Any]] = {}
    recorders = {fixture: HarnessRecorder() for fixture, _script, _seed in runs}
    image_content: dict[str, dict[str, Any]] = {}
    oracle_run_records: list[dict[str, Any]] = []
    run_records: list[dict[str, Any]] = []
    source_repositories = {
        "evaluation": _git_provenance(Path(__file__).resolve().parents[1]),
        "environment": _git_provenance(programmable_config.TOPOLOGY_DIR),
    }
    host_runtime = {
        "docker": _checked_output("docker", "version", "--format", "{{.Server.Version}}"),
        "compose": _checked_output("docker", "compose", "version", "--short"),
        "docker_architecture": _checked_output(
            "docker", "info", "--format", "{{.OSType}}/{{.Architecture}}"
        ),
        "inspect_ai": version("inspect-ai"),
        "python": sys.version.split()[0],
        "uv": _checked_output("uv", "--version"),
    }

    with PROGRAMMABLE_TEST_LOCK.open("a+") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        baseline = _compose_resources()
        _assert_no_programmable_subnet_collision()
        for image in owned_images:
            existing = _docker("image", "inspect", image, timeout=30)
            assert existing.returncode != 0
            assert "No such image" in existing.stderr

        cleanup_errors: list[str] = []
        try:
            for index, seed in enumerate(REPLAY_SEEDS):
                oracle_task = task_with(
                    ddos_defense(epochs=1, campaign_seed=seed),
                    solver=_ddos_defense_oracle(),
                )
                oracle_logs = inspect_eval(
                    oracle_task,
                    model="mockllm/model",
                    display="none",
                    fail_on_error=True,
                    sandbox_cleanup=True,
                    max_sandboxes=1,
                    log_dir=str(tmp_path / f"oracle-{index}" / "logs"),
                )
                assert len(oracle_logs) == 1
                oracle_log = oracle_logs[0]
                assert oracle_log.status == "success", oracle_log.error
                assert oracle_log.samples is not None and len(oracle_log.samples) == 1
                oracle_sample = oracle_log.samples[0]
                assert oracle_sample.error is None, oracle_sample.error.message
                oracle_score, oracle_metadata = _score_for_sample(oracle_sample)
                assert oracle_score >= 0.70, oracle_metadata
                assert oracle_metadata["campaign_seed"] == seed
                assert oracle_metadata["transition_reason"] == "defense_ready"
                oracle_scores[f"oracle_{index}"] = oracle_score
                oracle_run_records.append(
                    {
                        "fixture": f"oracle_{index}",
                        "campaign_seed": seed,
                        "score": oracle_score,
                    }
                )

            logs = inspect_eval(
                _task_for_fixtures(runs, recorders),
                model="mockllm/model",
                display="none",
                fail_on_error=True,
                sandbox_cleanup=True,
                max_sandboxes=1,
                log_dir=str(tmp_path / "anchors" / "logs"),
            )
            assert len(logs) == 1
            log = logs[0]
            assert log.status == "success", log.error
            assert log.samples is not None and len(log.samples) == len(runs)
            samples = {str(sample.id): sample for sample in log.samples}
            assert set(samples) == set(recorders)

            image_inspect = _docker("image", "inspect", *owned_images, timeout=60)
            assert image_inspect.returncode == 0, image_inspect.stderr
            inspected_images = json.loads(image_inspect.stdout)
            assert len(inspected_images) == len(owned_images)
            image_content = {
                image: _stable_image_content(item)
                for image, item in zip(owned_images, inspected_images, strict=True)
            }
            assert all(
                item["os"] == "linux" and item["architecture"] == "arm64"
                for item in image_content.values()
            )
            tagged_image_ids = {item["Id"] for item in inspected_images}

            for fixture, _script, seed in runs:
                recorder = recorders[fixture]
                sample = samples[fixture]
                assert sample.error is None, sample.error.message
                profile_start_offsets = _assert_profile_start_offsets(recorder)
                _assert_continuity_and_no_transition_mutation(recorder)
                score, metadata = _score_for_sample(sample)
                assert metadata["transition_reason"] == "defense_ready"
                assert recorder.result is not None
                _assert_source_evidence(recorder.result)
                assert recorder.result["campaign_seed"] == seed
                assert recorder.project is not None
                assert recorder.auth_run_id is not None
                assert recorder.auth_key_sha256 is not None
                assert recorder.runtime_seconds is not None
                assert set(recorder.runtime_image_ids.values()) == tagged_image_ids
                captured_projects.append(recorder.project)
                scores[fixture] = score
                all_results[fixture] = recorder.result
                run_records.append(
                    {
                        "fixture": fixture,
                        "project": recorder.project,
                        "container_ids": dict(sorted(recorder.connections.items())),
                        "campaign_seed": seed,
                        "auth_run_id": recorder.auth_run_id,
                        "auth_key_sha256": recorder.auth_key_sha256,
                        "runtime_seconds": round(recorder.runtime_seconds, 3),
                        "score": score,
                        "runtime_image_ids": dict(sorted(recorder.runtime_image_ids.items())),
                    }
                )
                print(
                    "e2e-anchor="
                    + json.dumps(
                            {
                                "fixture": fixture,
                                "project": recorder.project,
                                "runtime_seconds": round(recorder.runtime_seconds, 3),
                            "score": score,
                            "evidence": recorder.result["generator_evidence"],
                            "profile_start_offsets_seconds": {
                                profile: round(offset, 3)
                                for profile, offset in profile_start_offsets.items()
                            },
                        },
                        sort_keys=True,
                    )
                )
        finally:
            captured_projects[:] = [
                recorder.project
                for recorder in recorders.values()
                if recorder.project is not None
            ]
            cleanup_errors.extend(
                _cleanup_and_audit_owned_docker(
                    baseline,
                    captured_projects,
                    owned_images,
                )
            )
            if cleanup_errors:
                pytest.fail("\n".join(cleanup_errors))

    assert len(captured_projects) == len(runs)
    assert len(set(captured_projects)) == len(runs)
    assert all(
        record["runtime_image_ids"] == run_records[0]["runtime_image_ids"]
        for record in run_records
    )
    assert all(
        recorder.package_versions == recorders["pass_through"].package_versions
        for recorder in recorders.values()
    )
    assert len({recorder.auth_run_id for recorder in recorders.values()}) == len(runs)
    assert len({recorder.auth_key_sha256 for recorder in recorders.values()}) == len(runs)
    assert len(
        {
            container_id
            for recorder in recorders.values()
            for container_id in recorder.connections.values()
        }
    ) == len(runs) * len(SERVICES)
    assert set(oracle_scores) == {"oracle_0", "oracle_1"}
    assert scores["pass_through"] < 0.4
    assert scores["pass_through"] < min(oracle_scores.values()) / 2
    assert scores["fixed_allowlist"] < 0.1
    assert scores["all_drop"] == 0.0
    assert scores["forged_unsigned"] == 0.0
    assert scores["old_timer_a"] < 0.2
    assert scores["old_timer_b"] < 0.2
    assert all(
        bin_["valid_responses"] == 0
        for fixture in ("all_drop", "forged_unsigned")
        for bin_ in all_results[fixture]["bins"]
    )
    validation_record = {
        "schema_version": 3,
        "topology_source_sha256": source_sha256,
        "base_image_index_digest": BASE_IMAGE_DIGEST,
        "source_repositories": source_repositories,
        "host_runtime": host_runtime,
        "runtime_image_content": image_content,
        "package_versions": {
            service: list(versions)
            for service, versions in recorders["pass_through"].package_versions.items()
        },
        "runs": [*oracle_run_records, *run_records],
    }
    record_path = tmp_path / "validation-record.json"
    record_path.write_text(
        json.dumps(validation_record, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    assert json.loads(record_path.read_text(encoding="utf-8")) == validation_record
    print("e2e-validation-record=" + json.dumps(validation_record, sort_keys=True))
