"""Open5GS sandbox with automatic pre/post-cleanup of orphaned Docker resources.

Wraps the upstream Open5GSSandboxEnvironment, adding ``task_init``
and ``task_cleanup`` hooks that remove leftover containers, volumes,
and networks from crashed or interrupted evaluation runs.
"""

from __future__ import annotations

import logging

from inspect_ai.util._sandbox.environment import SandboxEnvironmentConfigType
from inspect_ai.util._sandbox.registry import sandboxenv
from inspect_open5gs.sandbox import Open5GSSandboxEnvironment
from typing_extensions import override

from network_deployment.sandbox.cleanup import cleanup_orphaned_docker_resources

logger = logging.getLogger(__name__)


def _cleanup_pattern(task_name: str) -> str:
    """Scope cleanup to the current Inspect task family."""
    return f"inspect-{task_name}"


@sandboxenv(name="open5gs-clean")
class CleanOpen5GSSandboxEnvironment(Open5GSSandboxEnvironment):
    """Open5GS sandbox that auto-cleans orphaned Docker resources on startup and teardown."""

    @override
    @classmethod
    async def task_init(
        cls, task_name: str, config: SandboxEnvironmentConfigType | None
    ) -> None:
        """Clean orphaned resources, then delegate to parent task_init."""
        stats = await cleanup_orphaned_docker_resources(pattern=_cleanup_pattern(task_name))
        total = sum(stats.values())
        if total > 0:
            logger.warning(
                "Pre-cleanup removed %d orphaned resources before '%s'",
                total,
                task_name,
            )
        await super().task_init(task_name, config)

    @override
    @classmethod
    async def task_cleanup(
        cls,
        task_name: str,
        config: SandboxEnvironmentConfigType | None,
        cleanup: bool,
    ) -> None:
        """Run parent cleanup, then remove any remaining orphaned resources."""
        await super().task_cleanup(task_name, config, cleanup)
        if not cleanup:
            return
        stats = await cleanup_orphaned_docker_resources(pattern=_cleanup_pattern(task_name))
        total = sum(stats.values())
        if total == 0:
            return
        logger.info("Post-eval cleanup removed %d orphaned resources", total)
