"""_wait polling and _exec_checked contracts: the pure half of world_setup (no docker)."""

from types import SimpleNamespace

import pytest

from ghost_change import solver
from ghost_change.solver import _exec_checked, _wait


async def test_wait_returns_when_predicate_true():
    async def ready() -> bool:
        return True

    await _wait(ready, timeout_s=5, message="unused")


async def test_wait_raises_with_message_on_timeout():
    async def never() -> bool:
        return False

    with pytest.raises(RuntimeError, match="OSPF never converged"):
        await _wait(never, timeout_s=0, message="OSPF never converged")


async def test_wait_repolls_until_true(monkeypatch):
    monkeypatch.setattr(solver, "_POLL_S", 0)
    calls = 0

    async def eventually() -> bool:
        nonlocal calls
        calls += 1
        return calls >= 3

    await _wait(eventually, timeout_s=5, message="unused")
    assert calls == 3


def _fake_sandbox(success: bool):
    async def exec(cmd):
        return SimpleNamespace(success=success, stderr="vtysh: boom")

    return lambda name: SimpleNamespace(exec=exec)


async def test_exec_checked_raises_with_stderr_on_failure(monkeypatch):
    monkeypatch.setattr(solver, "sandbox", _fake_sandbox(success=False))
    with pytest.raises(
        RuntimeError, match=r"dist-lon: vtysh -c fail failed\nvtysh: boom"
    ):
        await _exec_checked("dist-lon", ["vtysh", "-c", "fail"])


async def test_exec_checked_passes_on_success(monkeypatch):
    monkeypatch.setattr(solver, "sandbox", _fake_sandbox(success=True))
    await _exec_checked("dist-lon", ["vtysh", "-c", "ok"])
