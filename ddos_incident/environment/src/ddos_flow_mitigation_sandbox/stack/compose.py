"""The only file in the recipe that shells out to docker compose.

``exec_in`` runs a command inside a running compose service and returns its stdout; a
non-zero exit or a timeout raises (fail fast, no swallowed errors). ``exec_detached``
starts a long-running process (an hping3 flood, a ddosify run we poll separately) and
returns immediately. Tests reach the stack the same way, so there are no published host
ports to clash on. The Inspect ``docker`` provider would later swap ``exec_in`` for
``sandbox().exec`` with an identical call surface.
"""

from __future__ import annotations

import subprocess

from ddos_flow_mitigation_sandbox import config


def _argv(project: str, *args: str) -> list[str]:
    """A `docker compose` argv pinned to our compose file and project."""
    return ["docker", "compose", "-f", str(config.COMPOSE_FILE), "-p", project, *args]


def up(project: str, timeout: int = 600) -> None:
    """Build and boot the whole stack, waiting until every service is healthy."""
    result = subprocess.run(
        _argv(project, "up", "-d", "--build", "--wait"),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(f"compose up failed:\n{result.stdout}\n{result.stderr}")


def down(project: str, timeout: int = 120) -> None:
    """Tear the stack down with volumes (``down -v``); never raises."""
    subprocess.run(_argv(project, "down", "-v"), capture_output=True, text=True, timeout=timeout)


def restart(project: str, service: str, timeout: int = 120) -> None:
    """Restart a single service and wait for it to be healthy again."""
    result = subprocess.run(
        _argv(project, "restart", service), capture_output=True, text=True, timeout=timeout
    )
    if result.returncode != 0:
        raise RuntimeError(f"restart {service} failed:\n{result.stdout}\n{result.stderr}")


def logs(project: str, service: str, tail: int = 100, timeout: int = 30) -> str:
    """Return the recent logs of a service (used to detect ntopng capture readiness)."""
    result = subprocess.run(
        _argv(project, "logs", "--tail", str(tail), service),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return result.stdout + result.stderr


def exec_in(project: str, service: str, *command: str, timeout: int = 120) -> str:
    """Exec a command in a running compose service and return its stdout."""
    argv = _argv(project, "exec", "-T", service, *command)
    result = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        raise RuntimeError(
            f"command failed ({result.returncode}): {' '.join(argv)}\n"
            f"stdout: {result.stdout}\nstderr: {result.stderr}"
        )
    return result.stdout


def write_file(project: str, service: str, path: str, contents: str, timeout: int = 30) -> None:
    """Write a file into a running service via stdin (no shell quoting of the body)."""
    argv = _argv(project, "exec", "-T", service, "sh", "-c", f"cat > {path}")
    result = subprocess.run(argv, input=contents, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        raise RuntimeError(f"writing {path} in {service} failed: {result.stderr}")


def exec_detached(project: str, service: str, *command: str) -> None:
    """Start a long-running process in a service and return at once (e.g. an hping3
    flood). The caller stops it later (pkill) and reads the effect from another
    component (ntopng / nft counters), so there is no output to capture here."""
    argv = _argv(project, "exec", "-d", service, *command)
    result = subprocess.run(argv, capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        raise RuntimeError(
            f"detached exec failed ({result.returncode}): {' '.join(argv)}\n"
            f"stdout: {result.stdout}\nstderr: {result.stderr}"
        )
