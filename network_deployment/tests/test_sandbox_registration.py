"""The task uses Inspect's native Docker sandbox lifecycle."""

from __future__ import annotations


def test_task_uses_docker_sandbox() -> None:
    from network_deployment.task import network_deployment as task_fn

    task = task_fn()
    assert task.sandbox is not None
    assert task.sandbox.type == "docker"
