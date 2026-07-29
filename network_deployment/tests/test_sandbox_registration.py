"""The open5gs-clean sandbox type must be registered by importing the package.

task.py names sandbox=("open5gs-clean", ...), and the type only enters Inspect's
registry as a side effect of importing network_deployment.sandbox.open5gs_clean.
When that import was missing, every run died in eval setup with
"SandboxEnvironment type 'open5gs-clean' not recognized" while all 166 other
tests passed, so nothing caught it.
"""

from __future__ import annotations


def test_importing_the_package_registers_the_sandbox_type() -> None:
    import network_deployment  # noqa: F401
    from inspect_ai.util._sandbox.registry import registry_find_sandboxenv

    assert registry_find_sandboxenv("open5gs-clean") is not None


def test_the_task_asks_for_the_type_that_gets_registered() -> None:
    from network_deployment.task import network_deployment as task_fn

    task = task_fn()
    assert task.sandbox is not None
    assert task.sandbox.type == "open5gs-clean"
