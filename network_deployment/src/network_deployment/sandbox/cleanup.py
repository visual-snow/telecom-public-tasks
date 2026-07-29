"""Host-side Docker cleanup for orphaned end-to-end evaluation resources.

Orphaned containers, volumes, and networks from crashed or interrupted
evaluation runs can block subsequent evaluations due to port/volume
conflicts. This module detects and removes orphaned resources while
preserving any belonging to currently-active evaluation projects.
"""

from __future__ import annotations

import asyncio
import fcntl
import json
import logging

logger = logging.getLogger(__name__)

CMD_TIMEOUT = 30  # seconds for individual Docker commands
_CLEANUP_LOCK_PATH = "/tmp/.inspect-open5gs-cleanup.lock"


async def _run(
    *args: str, timeout: float = CMD_TIMEOUT
) -> tuple[str, str, int]:
    """Run a host-side command with timeout. Returns (stdout, stderr, returncode)."""
    proc = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    try:
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(), timeout=timeout
        )
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return "", f"Timed out after {timeout}s", 1
    return (
        stdout.decode().strip(),
        stderr.decode().strip(),
        proc.returncode or 0,
    )


def _try_acquire_lock(lock_fd) -> bool:
    """Try to acquire exclusive lock. Returns True if acquired."""
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


async def _get_active_projects() -> set[str]:
    """Return set of currently-running Docker Compose project names."""
    stdout, stderr, rc = await _run(
        "docker", "compose", "ls", "--format", "json"
    )
    if rc != 0 or not stdout:
        logger.debug("Could not list active compose projects: %s", stderr)
        return set()
    try:
        projects = json.loads(stdout)
        return {p["Name"] for p in projects if isinstance(p, dict) and "Name" in p}
    except (json.JSONDecodeError, KeyError) as exc:
        logger.debug("Failed to parse compose projects: %s", exc)
        return set()


async def _find_orphaned_projects(pattern: str, active: set[str]) -> set[str]:
    """Find compose project names for orphaned containers matching pattern."""
    stdout, _, rc = await _run(
        "docker", "ps", "-a",
        "--filter", f"name={pattern}",
        "--format", '{{index .Labels "com.docker.compose.project"}}',
    )
    if rc != 0 or not stdout:
        return set()

    all_projects = {line.strip() for line in stdout.splitlines() if line.strip()}
    return all_projects - active


async def _cleanup_orphaned_projects(pattern: str, active: set[str]) -> dict[str, int]:
    """Remove orphaned compose projects atomically via compose down."""
    orphaned = await _find_orphaned_projects(pattern, active)
    stats = {"containers": 0, "volumes": 0, "networks": 0}

    for project_name in orphaned:
        _, stderr, rc = await _run(
            "docker", "compose", "-p", project_name, "down", "-v", "--remove-orphans",
            timeout=60,
        )
        if rc == 0:
            logger.info("Cleaned orphaned project: %s", project_name)
            stats["containers"] += 1
            continue
        logger.warning("Failed to clean project %s: %s", project_name, stderr)

    return stats


async def _get_container_project(container_id: str) -> str | None:
    """Get the compose project label from a container."""
    stdout, _, rc = await _run(
        "docker", "inspect",
        "--format", '{{index .Config.Labels "com.docker.compose.project"}}',
        container_id,
    )
    if rc != 0 or not stdout:
        return None
    return stdout


async def _remove_containers(pattern: str, active: set[str]) -> int:
    """Remove orphaned containers matching pattern, skipping active projects."""
    stdout, _, rc = await _run(
        "docker", "ps", "-a", "--filter", f"name={pattern}", "--format", "{{.ID}}"
    )
    if rc != 0 or not stdout:
        return 0

    container_ids = stdout.splitlines()
    removed = 0
    for cid in container_ids:
        project = await _get_container_project(cid)
        if project and project in active:
            logger.debug("Skipping container %s (active project %s)", cid[:12], project)
            continue
        _, stderr, rc = await _run("docker", "rm", "-f", cid)
        if rc == 0:
            removed += 1
            logger.info("Removed orphaned container %s (project: %s)", cid[:12], project)
            continue
        logger.warning("Failed to remove container %s: %s", cid[:12], stderr)
    return removed


async def _remove_volumes(pattern: str, active: set[str]) -> int:
    """Remove orphaned volumes matching pattern, skipping those from active projects."""
    stdout, _, rc = await _run(
        "docker", "volume", "ls", "--filter", f"name={pattern}", "--format", "{{.Name}}"
    )
    if rc != 0 or not stdout:
        return 0

    removed = 0
    for name in stdout.splitlines():
        # Volume names follow: <project>_<volume_name>
        project = name.split("_")[0] if "_" in name else None
        if project and project in active:
            logger.debug("Skipping volume %s (active project %s)", name, project)
            continue
        _, stderr, rc = await _run("docker", "volume", "rm", name)
        if rc == 0:
            removed += 1
            logger.info("Removed orphaned volume %s", name)
            continue
        logger.warning("Failed to remove volume %s: %s", name, stderr)
    return removed


async def _remove_networks(pattern: str, active: set[str]) -> int:
    """Remove orphaned networks matching pattern, skipping those from active projects."""
    stdout, _, rc = await _run(
        "docker", "network", "ls", "--filter", f"name={pattern}", "--format", "{{.Name}}"
    )
    if rc != 0 or not stdout:
        return 0

    removed = 0
    for name in stdout.splitlines():
        project = name.split("_")[0] if "_" in name else None
        if project and project in active:
            logger.debug("Skipping network %s (active project %s)", name, project)
            continue
        _, stderr, rc = await _run("docker", "network", "rm", name)
        if rc == 0:
            removed += 1
            logger.info("Removed orphaned network %s", name)
            continue
        logger.warning("Failed to remove network %s: %s", name, stderr)
    return removed


async def _do_cleanup(pattern: str) -> dict[str, int]:
    """Execute the full cleanup pipeline (called under lock)."""
    active = await _get_active_projects()
    if active:
        logger.info(
            "Active compose projects (will be preserved): %s",
            ", ".join(sorted(active)),
        )

    # Try project-level compose down first (atomic, handles all resources)
    project_stats = await _cleanup_orphaned_projects(pattern, active)

    # Fall back to individual resource removal for anything missed
    container_stats = await _remove_containers(pattern, active)
    volume_stats = await _remove_volumes(pattern, active)
    network_stats = await _remove_networks(pattern, active)

    return {
        "containers": project_stats["containers"] + container_stats,
        "volumes": project_stats["volumes"] + volume_stats,
        "networks": project_stats["networks"] + network_stats,
    }


async def cleanup_orphaned_docker_resources(
    pattern: str = "inspect-open5gs",
) -> dict[str, int]:
    """Remove orphaned Docker resources from previous evaluation runs.

    Uses a file-based lock to prevent concurrent cleanup races.
    Detects currently-active Docker Compose projects and skips their
    resources. Prefers atomic `docker compose down` per orphaned project,
    falling back to individual resource removal.

    Args:
        pattern: Name prefix for resources to clean up.

    Returns:
        Dict with counts: {"containers": N, "volumes": N, "networks": N}
    """
    empty: dict[str, int] = {"containers": 0, "volumes": 0, "networks": 0}

    lock_fd = open(_CLEANUP_LOCK_PATH, "w")
    if not _try_acquire_lock(lock_fd):
        logger.info("Another cleanup in progress, skipping")
        lock_fd.close()
        return empty

    try:
        stats = await _do_cleanup(pattern)
        total = sum(stats.values())
        if total > 0:
            logger.warning(
                "Cleaned up %d orphaned Docker resources: %s",
                total,
                ", ".join(f"{k}={v}" for k, v in stats.items() if v > 0),
            )
            return stats
        logger.info("No orphaned Docker resources found matching '%s'", pattern)
        return stats
    except Exception:
        logger.warning(
            "Pre-cleanup failed (evaluation will proceed anyway)", exc_info=True
        )
        return empty
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        lock_fd.close()
