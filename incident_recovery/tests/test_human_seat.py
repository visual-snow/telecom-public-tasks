import http.client
import importlib.util
import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import ThreadingHTTPServer

import pytest
import yaml

from .conftest import ENV_DIR

SESSION_MODULE = ENV_DIR / "images" / "seat-term" / "session.py"
CONSOLE = ENV_DIR / "seat-console" / "console.html"
NGINX = ENV_DIR / "seat-console" / "nginx.conf"
NGINX_MAIN = ENV_DIR / "seat-console" / "nginx-main.conf"
TERM_DOCKERFILE = ENV_DIR / "images" / "seat-term" / "Dockerfile"
TERM_SHELL = ENV_DIR / "images" / "seat-term" / "human-shell"
HOST_DOCKERFILE = ENV_DIR / "images" / "host" / "Dockerfile"
BASE_COMPOSE = ENV_DIR / "compose.yaml"

# Two checks below shell out to tools that are not Python dependencies and are
# not declared anywhere: the sibling families promise `uv run pytest` passes with
# no Docker daemon, and an unguarded FileNotFoundError here breaks that promise
# on the first machine without node or the compose plugin installed.
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
needs_compose_cli = pytest.mark.skipif(
    shutil.which("docker") is None, reason="docker CLI not installed"
)


def _nginx_block(config, marker):
    start = config.index(marker)
    opening = config.index("{", start)
    depth = 0
    for offset, char in enumerate(config[opening:], opening):
        depth += char == "{"
        depth -= char == "}"
        if depth == 0:
            return config[start : offset + 1]
    raise AssertionError(f"unclosed nginx block: {marker}")


def _load_session_module():
    spec = importlib.util.spec_from_file_location("seat_session", SESSION_MODULE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_human_seat_session_module_exists():
    assert SESSION_MODULE.is_file()


def test_human_console_assets_exist():
    assert CONSOLE.is_file()
    assert NGINX.is_file()
    assert NGINX_MAIN.is_file()
    assert TERM_DOCKERFILE.is_file()
    assert TERM_SHELL.is_file()


def test_glpi_cold_seed_has_a_real_startup_grace_period():
    glpi_db = yaml.safe_load(BASE_COMPOSE.read_text())["services"]["glpi-db"]
    assert glpi_db["healthcheck"]["start_period"] == "180s"


def test_human_console_has_safe_infrastructure_failure_completion():
    console = CONSOLE.read_text()
    assert 'infrastructure_failure: "Episode invalidated"' in console
    assert "This attempt will not be scored. Please contact the evaluator." in console


class Clock:
    def __init__(self, now=0.0):
        self.now = now

    def __call__(self):
        return self.now


class FakeRPC:
    def __init__(self, clock=None):
        self.calls = []
        self.clock = clock or Clock()
        self.running = False
        self.accumulated = 0.0
        self.running_since = None
        self.fail = []
        self.error_type = RuntimeError
        self.completed = {}
        self.next_id = 0

    def _elapsed(self):
        elapsed = self.accumulated
        if self.running:
            elapsed += self.clock() - self.running_since
        return max(0, int(elapsed))

    def call(self, method, **params):
        assert method == "status"
        return status_text(self.running, self._elapsed())

    def new_request_id(self):
        self.next_id += 1
        return f"seat-fake-{self.next_id}"

    def call_owned(self, request_id, method, **params):
        if request_id in self.completed:
            return self.completed[request_id]
        self.calls.append((method, params))
        result = None
        if method == "start" and not self.running:
            self.running = True
            self.running_since = self.clock()
        elif method == "stop" and self.running:
            self.accumulated = self._elapsed()
            self.running = False
            self.running_since = None
        self.completed[request_id] = result
        if self.fail and self.fail[0] == method:
            self.fail.pop(0)
            raise self.error_type("rpc timeout")
        return result

    def cleanup_owned(self, keep=None, force=False):
        pass


class FakeGate:
    def __init__(self, closed=False):
        self.closed = closed
        self.ticket_ids = []

    def ticket_closed(self, ticket_id):
        self.ticket_ids.append(ticket_id)
        return self.closed


def status_text(running, seconds):
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    phase = "Running" if running else "Stopped"
    return f"\x1b[1mStatus:\x1b[0m {phase}  \x1b[1mTime:\x1b[0m {hours}:{minutes:02}:{seconds:02}"


class ExitAfterAcceptRPC:
    def __init__(self, session, running, elapsed):
        self.session = session
        self.running = running
        self.elapsed = elapsed
        self.alive = True
        self.owned_calls = []
        self.new_ids = 0

    def new_request_id(self):
        self.new_ids += 1
        return f"seat-fixed-{self.new_ids}"

    def call(self, method, **params):
        assert method == "status"
        if not self.alive:
            raise self.session.Unavailable("Inspect exited")
        return status_text(self.running, self.elapsed)

    def call_owned(self, request_id, method, **params):
        self.owned_calls.append((request_id, method, params))
        if len(self.owned_calls) == 1:
            self.alive = False
            raise self.session.Unavailable("accepted but response was late")
        return None

    def cleanup_owned(self, keep=None, force=False):
        pass


class LostControlRPC(ExitAfterAcceptRPC):
    def __init__(self, session, initial_running, initial_elapsed, accepted_elapsed):
        super().__init__(session, initial_running, initial_elapsed)
        self.accepted_elapsed = accepted_elapsed

    def call(self, method, **params):
        assert method == "status"
        return status_text(self.running, self.elapsed)

    def call_owned(self, request_id, method, **params):
        self.owned_calls.append((request_id, method, params))
        if method == "start":
            self.running = True
        elif method == "stop":
            self.running = False
        self.elapsed = self.accepted_elapsed
        raise self.session.Unavailable("accepted but response was lost")


class LiveStatusRPC:
    def __init__(self, running=False, elapsed=0):
        self.running = running
        self.elapsed = elapsed

    def call(self, method, **params):
        assert method == "status"
        return status_text(self.running, self.elapsed)

    def cleanup_owned(self, keep=None, force=False):
        pass


class RecoveringInfrastructureRPC:
    def __init__(self, session, submission_failures=0):
        self.session = session
        self.submission_failures = submission_failures
        self.status_failures = 1
        self.owned_calls = []
        self.cleanup_calls = []
        self.new_ids = 0

    def new_request_id(self):
        self.new_ids += 1
        return "seat-infrastructure"

    def call(self, method, **params):
        assert method == "status"
        if self.status_failures:
            self.status_failures -= 1
            raise self.session.Unavailable("Inspect control timed out")
        return status_text(True, 3)

    def call_owned(self, request_id, method, **params):
        self.owned_calls.append((request_id, method, params))
        if self.submission_failures:
            self.submission_failures -= 1
            raise self.session.Unavailable("Inspect control timed out")

    def cleanup_owned(self, keep=None, force=False):
        self.cleanup_calls.append((keep, force))


def write_run(control_dir, run_id="run-a", ticket_id=41, limit=10):
    control_dir.mkdir(exist_ok=True)
    (control_dir / "run.json").write_text(
        json.dumps(
            {
                "run_id": run_id,
                "canonical_ticket_id": ticket_id,
                "active_limit_s": limit,
            }
        )
    )


def write_state(control_dir, **overrides):
    state = {
        "run_id": "run-a",
        "phase": "brief",
        "accumulated_s": 0.0,
        "running_since": None,
        "end_reason": None,
        "pending_action": None,
        "pending_request_id": None,
        "pending_elapsed_s": None,
    }
    state.update(overrides)
    (control_dir / "session.json").write_text(json.dumps(state))


def test_lifecycle_restores_paused_time_and_new_run_resets_state(tmp_path):
    session = _load_session_module()
    write_run(tmp_path)
    clock = Clock()
    rpc = FakeRPC(clock)
    rpc.error_type = session.Unavailable
    control = session.SessionController(tmp_path, rpc, FakeGate(), now=clock)

    assert control.action("start")["phase"] == "running"
    clock.now = 2.5
    running_after_restart = session.SessionController(tmp_path, rpc, FakeGate(), now=clock)
    assert running_after_restart.snapshot()["elapsed_s"] == 2
    clock.now = 4.75
    paused = running_after_restart.action("pause")
    assert paused["phase"] == "paused"
    assert paused["elapsed_s"] == 4

    clock.now = 50
    restored = session.SessionController(tmp_path, rpc, FakeGate(), now=clock)
    assert restored.snapshot()["elapsed_s"] == 4
    write_run(tmp_path, run_id="run-b", ticket_id=99)
    assert restored.snapshot() == {
        "ready": False,
        "phase": "brief",
        "elapsed_s": 0,
        "remaining_s": 10,
        "can_submit": False,
        "end_reason": None,
    }


def test_lifecycle_rejects_invalid_transitions_and_deduplicates_actions(tmp_path):
    session = _load_session_module()
    write_run(tmp_path)
    rpc = FakeRPC()
    rpc.error_type = session.Unavailable
    control = session.SessionController(tmp_path, rpc, FakeGate(), now=Clock())

    with pytest.raises(session.Conflict):
        control.action("pause")
    control.action("start")
    control.action("start")
    control.action("resume")
    assert rpc.calls == [("start", {})]
    control.action("pause")
    with pytest.raises(session.Conflict):
        control.action("submit")


def test_submit_checks_only_bound_ticket_and_timeout_rpc_failure_invalidates(tmp_path):
    session = _load_session_module()
    write_run(tmp_path, ticket_id=73, limit=5)
    clock = Clock()
    rpc = FakeRPC(clock)
    rpc.error_type = session.Unavailable
    gate = FakeGate()
    control = session.SessionController(tmp_path, rpc, gate, now=clock)
    control.action("start")
    gate.ticket_ids.clear()

    with pytest.raises(session.Conflict, match="not closed"):
        control.action("submit")
    assert gate.ticket_ids == [73]
    assert not any(call[0] == "submit" for call in rpc.calls)

    rpc.fail = ["submit"]
    clock.now = 5
    control.watchdog_once()
    ended = control.snapshot()
    assert ended["phase"] == "ended"
    assert ended["end_reason"] == "infrastructure_failure"
    assert rpc.calls[-1] == ("submit", {"answer": "TIMEOUT"})


def test_running_control_failure_persistently_invalidates_and_denies_access(tmp_path):
    session = _load_session_module()
    write_run(tmp_path)
    write_state(tmp_path, phase="running", accumulated_s=2, running_since=0)
    rpc = RecoveringInfrastructureRPC(session)
    control = session.SessionController(tmp_path, rpc, FakeGate(), now=Clock(3))

    control.watchdog_once()
    snapshot = control.snapshot()

    assert snapshot["ready"] is True
    assert snapshot["phase"] == "ended"
    assert snapshot["end_reason"] == "infrastructure_failure"
    assert control.access_allowed() is False
    persisted = json.loads((tmp_path / "session.json").read_text())
    assert persisted["phase"] == "ended"
    assert persisted["end_reason"] == "infrastructure_failure"
    assert persisted["pending_action"] == "infrastructure_failure"
    assert persisted["pending_request_id"] == "seat-infrastructure"
    assert persisted["pending_elapsed_s"] == 5
    assert rpc.owned_calls == []


def test_infrastructure_submission_retries_with_one_stable_request_id(tmp_path):
    session = _load_session_module()
    write_run(tmp_path)
    write_state(tmp_path, phase="running", running_since=0)
    rpc = RecoveringInfrastructureRPC(session, submission_failures=1)
    control = session.SessionController(tmp_path, rpc, FakeGate(), now=Clock(3))

    control.watchdog_once()
    assert control.snapshot()["end_reason"] == "infrastructure_failure"
    with pytest.raises(session.Unavailable):
        control.watchdog_once()
    persisted = json.loads((tmp_path / "session.json").read_text())
    assert persisted["pending_request_id"] == "seat-infrastructure"

    session.SessionController(tmp_path, rpc, FakeGate(), now=Clock(30)).watchdog_once()

    persisted = json.loads((tmp_path / "session.json").read_text())
    assert persisted["phase"] == "ended"
    assert persisted["end_reason"] == "infrastructure_failure"
    assert persisted["pending_action"] is None
    assert rpc.new_ids == 1
    assert rpc.owned_calls == [
        (
            "seat-infrastructure",
            "submit",
            {"answer": "INFRASTRUCTURE_FAILURE"},
        ),
        (
            "seat-infrastructure",
            "submit",
            {"answer": "INFRASTRUCTURE_FAILURE"},
        ),
    ]


def test_successful_start_keeps_watchdog_ready_without_routine_status(tmp_path):
    session = _load_session_module()
    write_run(tmp_path, limit=20_000)
    clock = Clock()

    class CountingRPC(FakeRPC):
        status_calls = 0

        def call(self, method, **params):
            self.status_calls += 1
            return super().call(method, **params)

    rpc = CountingRPC(clock)
    control = session.SessionController(tmp_path, rpc, FakeGate(), now=clock)

    assert control.action("start")["ready"] is True
    lifecycle_status_calls = rpc.status_calls
    for elapsed in (4.999, 5.0, 50.0, 5_000.0):
        clock.now = elapsed
        control.watchdog_once()

    assert rpc.status_calls == lifecycle_status_calls
    assert control.snapshot()["phase"] == "running"


def test_successful_action_preflight_keeps_watchdog_ready(tmp_path):
    session = _load_session_module()
    write_run(tmp_path, limit=20_000)
    clock = Clock()

    class CountingRPC(FakeRPC):
        status_calls = 0

        def call(self, method, **params):
            self.status_calls += 1
            return super().call(method, **params)

    rpc = CountingRPC(clock)
    control = session.SessionController(tmp_path, rpc, FakeGate(), now=clock)
    control.action("start")

    clock.now = 5
    with pytest.raises(session.Conflict, match="not closed"):
        control.action("submit")
    preflight_status_calls = rpc.status_calls

    for elapsed in (9.999, 10, 100):
        clock.now = elapsed
        control.watchdog_once()

    assert rpc.status_calls == preflight_status_calls


def test_restarted_controller_checks_liveness_once_then_stays_ready(tmp_path):
    session = _load_session_module()
    write_run(tmp_path, limit=20_000)
    write_state(tmp_path, phase="running", running_since=0)
    clock = Clock()

    class CountingRPC(FakeRPC):
        status_calls = 0

        def call(self, method, **params):
            self.status_calls += 1
            return super().call(method, **params)

    rpc = CountingRPC(clock)
    rpc.running = True
    rpc.running_since = 0
    control = session.SessionController(tmp_path, rpc, FakeGate(), now=clock)

    assert control.snapshot()["ready"] is False
    control.watchdog_once()
    assert control.snapshot()["ready"] is True
    assert rpc.status_calls == 1

    for elapsed in (5, 50, 5_000):
        clock.now = elapsed
        control.watchdog_once()

    assert rpc.status_calls == 1


@pytest.mark.parametrize(
    ("phase", "action"),
    [("running", "start"), ("running", "resume"), ("paused", "pause")],
)
def test_reload_duplicate_action_preserves_unready_cache(tmp_path, phase, action):
    session = _load_session_module()
    write_run(tmp_path)
    write_state(
        tmp_path,
        phase=phase,
        running_since=0 if phase == "running" else None,
    )

    class CountingRPC(FakeRPC):
        status_calls = 0

        def call(self, method, **params):
            self.status_calls += 1
            return super().call(method, **params)

    rpc = CountingRPC()
    control = session.SessionController(tmp_path, rpc, FakeGate(), now=Clock())

    result = control.action(action)

    assert result["ready"] is False
    assert result["phase"] == phase
    assert rpc.status_calls == 0


def test_watchdog_timeout_precedes_liveness_check(tmp_path):
    session = _load_session_module()
    write_run(tmp_path, limit=4)
    write_state(tmp_path, phase="running", running_since=0)
    clock = Clock(4)

    class CountingRPC(FakeRPC):
        status_calls = 0

        def call(self, method, **params):
            self.status_calls += 1
            return super().call(method, **params)

    rpc = CountingRPC(clock)
    control = session.SessionController(tmp_path, rpc, FakeGate(), now=clock)
    assert control.snapshot()["ready"] is False
    assert rpc.status_calls == 0

    control.watchdog_once()

    assert rpc.status_calls == 0
    assert rpc.calls[-1] == ("submit", {"answer": "TIMEOUT"})
    assert control.snapshot()["end_reason"] == "timeout"


def test_first_restart_liveness_failure_invalidates_running_episode(tmp_path):
    session = _load_session_module()
    write_run(tmp_path, limit=20)
    write_state(tmp_path, phase="running", running_since=0)
    clock = Clock(5)

    class FailingLivenessRPC(FakeRPC):
        fail_status = False

        def call(self, method, **params):
            if self.fail_status:
                raise session.Unavailable("restart status timed out")
            return super().call(method, **params)

    rpc = FailingLivenessRPC(clock)
    rpc.fail_status = True
    control = session.SessionController(tmp_path, rpc, FakeGate(), now=clock)

    control.watchdog_once()

    assert control.snapshot()["end_reason"] == "infrastructure_failure"
    assert control.access_allowed() is False


def test_run_reset_clears_readiness(tmp_path):
    session = _load_session_module()
    write_run(tmp_path)
    clock = Clock()
    rpc = FakeRPC(clock)
    control = session.SessionController(tmp_path, rpc, FakeGate(), now=clock)
    assert control.action("start")["ready"] is True

    write_run(tmp_path, run_id="run-b")
    snapshot = control.snapshot()

    assert snapshot["ready"] is False
    assert control._snapshot_liveness_ready is False


def test_rpc_is_atomic_bounded_and_validates_response_identity(tmp_path):
    session = _load_session_module()
    root = tmp_path / "human_agent"
    requests = root / "requests"
    responses = root / "responses"
    requests.mkdir(parents=True)
    responses.mkdir()

    def respond():
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            files = list(requests.glob("*.json"))
            if files:
                request = json.loads(files[0].read_text())
                assert files[0].name == f"{request['id']}.json"
                assert request["method"] == "start"
                assert request["params"] == {}
                (responses / files[0].name).write_text(
                    json.dumps({"id": "wrong-id", "result": "ok", "error": None})
                )
                return
            time.sleep(0.005)

    worker = threading.Thread(target=respond)
    worker.start()
    rpc = session.RPCBridge(root, timeout_s=0.5, poll_s=0.005)
    with pytest.raises(session.Unavailable, match="response id"):
        rpc.call("start")
    worker.join()
    assert list(requests.iterdir()) == []
    assert list(responses.iterdir()) == []

    with pytest.raises(session.Unavailable, match="timed out"):
        timed_out_rpc = session.RPCBridge(root, timeout_s=0.02, poll_s=0.005, stale_s=30)
        timed_out_rpc.call("stop")
    pending = list(requests.iterdir())
    assert len(pending) == 1
    assert pending[0].name.startswith("seat-status-")
    timed_out_rpc.cleanup_owned()
    assert pending[0].exists()
    old = time.time() - 31
    os.utime(pending[0], (old, old))
    timed_out_rpc.cleanup_owned()
    assert list(requests.iterdir()) == []
    assert list(responses.iterdir()) == []


def test_owned_rpc_timeout_preserves_request_and_recovers_late_response(tmp_path):
    session = _load_session_module()
    root = tmp_path / "human_agent"
    requests = root / "requests"
    responses = root / "responses"
    requests.mkdir(parents=True)
    responses.mkdir()
    rpc = session.RPCBridge(root, timeout_s=0.02, poll_s=0.005)
    request_id = rpc.new_request_id()

    with pytest.raises(session.Unavailable, match="timed out"):
        rpc.call_owned(request_id, "submit", answer="")
    request_path = requests / f"{request_id}.json"
    assert request_path.exists()
    request_path.unlink()  # Inspect consumed it before exiting.
    (responses / f"{request_id}.json").write_text(
        json.dumps({"id": request_id, "result": None, "error": None})
    )

    assert rpc.call_owned(request_id, "submit", answer="") is None
    assert request_path.exists() is False
    assert (responses / f"{request_id}.json").exists()
    rpc.cleanup_owned()
    assert list(requests.iterdir()) == []
    assert list(responses.iterdir()) == []


def test_end_retry_reuses_owned_response_when_state_save_fails(tmp_path, monkeypatch):
    session = _load_session_module()
    write_run(tmp_path)
    write_state(tmp_path, phase="running", running_since=0)
    rpc = FakeRPC()
    rpc.running = True
    rpc.running_since = 0
    control = session.SessionController(tmp_path, rpc, FakeGate(closed=True), now=Clock())
    real_save = control._save
    failed = False

    def fail_completed_save_once():
        nonlocal failed
        if control.state["phase"] == "ended" and not failed:
            failed = True
            raise OSError("disk full")
        real_save()

    monkeypatch.setattr(control, "_save", fail_completed_save_once)
    with pytest.raises(OSError, match="disk full"):
        control.action("submit")

    persisted = json.loads((tmp_path / "session.json").read_text())
    assert persisted["pending_action"] == "submit"
    assert control.action("submit")["phase"] == "ended"
    assert json.loads((tmp_path / "session.json").read_text())["phase"] == "ended"
    assert [call for call in rpc.calls if call[0] == "submit"] == [("submit", {"answer": ""})]


def test_stale_rpc_directories_are_not_ready_and_ended_reload_is_ready(tmp_path):
    session = _load_session_module()
    write_run(tmp_path)
    root = tmp_path / "human_agent"
    (root / "requests").mkdir(parents=True)
    (root / "responses").mkdir()
    rpc = session.RPCBridge(root, timeout_s=0.02, poll_s=0.005)

    control = session.SessionController(tmp_path, rpc, FakeGate(), now=Clock())
    assert control.snapshot()["ready"] is False

    write_state(tmp_path, phase="ended", end_reason="submitted")
    ended = session.SessionController(tmp_path, rpc, FakeGate(), now=Clock())
    assert ended.snapshot()["ready"] is True
    assert ended.snapshot()["phase"] == "ended"


def test_run_reset_cleans_only_seat_owned_rpc_artifacts(tmp_path):
    session = _load_session_module()
    write_run(tmp_path, run_id="run-b")
    write_state(
        tmp_path,
        run_id="run-a",
        phase="running",
        running_since=1,
        pending_action="pause",
        pending_request_id="seat-old",
    )
    root = tmp_path / "human_agent"
    requests = root / "requests"
    responses = root / "responses"
    requests.mkdir(parents=True)
    responses.mkdir()
    for directory in (requests, responses):
        (directory / "seat-old.json").write_text("{}")
        (directory / "unrelated.json").write_text("{}")

    rpc = session.RPCBridge(root, timeout_s=0.01, poll_s=0.002)
    session.SessionController(tmp_path, rpc, FakeGate(), now=Clock()).snapshot()

    assert not (requests / "seat-old.json").exists()
    assert all(path.name.startswith("seat-status-") for path in requests.glob("seat-*.json"))
    assert not (responses / "seat-old.json").exists()
    assert (requests / "unrelated.json").exists()
    assert (responses / "unrelated.json").exists()


@pytest.mark.parametrize(
    ("action", "phase", "reason", "answer"),
    [
        ("abandon", "paused", "abandoned", "ABANDON"),
    ],
)
def test_late_end_response_finalizes_after_inspect_exits(tmp_path, action, phase, reason, answer):
    session = _load_session_module()
    write_run(tmp_path, limit=5)
    write_state(
        tmp_path,
        phase=phase,
        accumulated_s=5,
        running_since=0 if phase == "running" else None,
    )
    rpc = ExitAfterAcceptRPC(session, phase == "running", 5)
    control = session.SessionController(tmp_path, rpc, FakeGate(closed=True), now=Clock(0))

    with pytest.raises(session.Unavailable):
        if action == "timeout":
            control.watchdog_once()
        else:
            control.action(action)
    pending = json.loads((tmp_path / "session.json").read_text())
    assert pending["pending_action"] == action
    assert pending["pending_request_id"] == "seat-fixed-1"

    restored = session.SessionController(tmp_path, rpc, FakeGate(closed=True), now=Clock(50))
    restored.watchdog_once()
    snapshot = restored.snapshot()
    assert snapshot["phase"] == "ended"
    assert snapshot["end_reason"] == reason
    assert rpc.new_ids == 1
    assert {request_id for request_id, _, _ in rpc.owned_calls} == {"seat-fixed-1"}
    assert rpc.owned_calls[0][1:] == ("submit", {"answer": answer})


@pytest.mark.parametrize("action", ["submit", "timeout", "pause"])
def test_running_action_timeout_returns_persisted_infrastructure_failure(tmp_path, action):
    session = _load_session_module()
    write_run(tmp_path, limit=5)
    write_state(tmp_path, phase="running", accumulated_s=5, running_since=0)
    rpc = ExitAfterAcceptRPC(session, True, 5)
    control = session.SessionController(tmp_path, rpc, FakeGate(closed=True), now=Clock(0))

    snapshot = control.action(action) if action != "timeout" else None
    if action == "timeout":
        control.watchdog_once()
        snapshot = control.snapshot()

    assert snapshot["phase"] == "ended"
    assert snapshot["end_reason"] == "infrastructure_failure"
    assert control.access_allowed() is False
    persisted = json.loads((tmp_path / "session.json").read_text())
    assert persisted["pending_request_id"] == "seat-fixed-2"


def test_lost_start_reconciles_automatically_from_remote_active_time(tmp_path):
    session = _load_session_module()
    write_run(tmp_path)
    clock = Clock(0)
    rpc = LostControlRPC(session, False, 0, accepted_elapsed=2)
    control = session.SessionController(tmp_path, rpc, FakeGate(), now=clock)

    with pytest.raises(session.Unavailable):
        control.action("start")
    clock.now = 100
    restored = session.SessionController(tmp_path, rpc, FakeGate(), now=clock)
    restored.watchdog_once()
    snapshot = restored.snapshot()
    assert snapshot["phase"] == "running"
    assert snapshot["elapsed_s"] == 2


def test_lost_pause_invalidates_the_running_episode(tmp_path):
    session = _load_session_module()
    write_run(tmp_path)
    write_state(tmp_path, phase="running", running_since=0)
    clock = Clock(4)
    rpc = LostControlRPC(session, True, 4, accepted_elapsed=5)
    control = session.SessionController(tmp_path, rpc, FakeGate(), now=clock)

    snapshot = control.action("pause")
    clock.now = 100
    restored = session.SessionController(tmp_path, rpc, FakeGate(), now=clock).snapshot()
    assert snapshot["phase"] == "ended"
    assert restored["end_reason"] == "infrastructure_failure"
    assert restored["elapsed_s"] == 4


def test_retry_reconciles_a_start_accepted_before_rpc_timeout(tmp_path):
    session = _load_session_module()
    write_run(tmp_path)
    rpc = FakeRPC()
    rpc.error_type = session.Unavailable
    rpc.fail = ["start"]
    control = session.SessionController(tmp_path, rpc, FakeGate(), now=Clock())

    with pytest.raises(session.Unavailable):
        control.action("start")
    control.watchdog_once()
    assert control.snapshot()["phase"] == "running"
    assert control.action("start")["phase"] == "running"
    assert [method for method, _ in rpc.calls] == ["start"]


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.payload


class FakeWebResponse:
    def __init__(self, body="", headers=None, url="http://app/"):
        self.body = body.encode()
        self.headers = headers or {}
        self.url = url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.body

    def geturl(self):
        return self.url


class FakeWebSession:
    def __init__(self):
        self.calls = []
        self.cookies = []

    def open(self, request, timeout):
        raw = request.data or b""
        body = urllib.parse.parse_qs(raw.decode())
        self.calls.append(
            (
                request.full_url,
                request.get_method(),
                body,
                dict(request.header_items()),
                raw,
            )
        )
        if request.full_url == "http://zabbix/index.php" and request.get_method() == "GET":
            return FakeWebResponse(
                '<form><input type="hidden" name="_csrf_token" value="z-csrf">'
                '<input name="name"><input name="password">'
                '<button type="submit" name="enter" value="Sign in">Sign in</button></form>',
                url=request.full_url,
            )
        if request.full_url == "http://zabbix/index.php":
            self.cookies = [("zbx_session", "z-session")]
            return FakeWebResponse("signed in", url=request.full_url)
        if request.full_url.endswith("zabbix.php?action=problem.view"):
            return FakeWebResponse("Problems Administration", url=request.full_url)
        if request.full_url == "http://glpi/front/login.php" and request.get_method() == "GET":
            return FakeWebResponse(
                '<form><input type="hidden" name="_glpi_csrf_token" value="g-csrf">'
                '<input id="login_name" name="field7">'
                '<input id="login_password" name="field9">'
                '<input type="submit" name="submit" value="Sign in"></form>',
                url=request.full_url,
            )
        if request.full_url == "http://glpi/front/login.php":
            self.cookies = [("glpi_session_1", "g-session")]
            return FakeWebResponse("signed in", url=request.full_url)
        if request.full_url.endswith("front/ticket.php"):
            return FakeWebResponse("Tickets Logout", url=request.full_url)
        if request.full_url == "http://mattermost/api/v4/users/login":
            return FakeWebResponse('{"id":"agent-id"}', {"Token": "m-session"}, request.full_url)
        if request.full_url == "http://mattermost/api/v4/users/me":
            return FakeWebResponse('{"id":"agent-id"}', url=request.full_url)
        raise AssertionError(request.full_url)


def test_server_side_app_bootstrap_mints_sessions_without_browser_credentials():
    session = _load_session_module()
    web = FakeWebSession()
    bootstrap = session.AppSessionBootstrap(
        zabbix=("http://zabbix", "Admin", "zabbix"),
        glpi=("http://glpi", "glpi", "glpi"),
        mattermost=("http://mattermost", "agent", "Noc-seed-pw-1"),
        session_factory=lambda: web,
    )

    zabbix = bootstrap.create("zabbix")
    assert zabbix == {
        "location": "/zabbix.php?action=problem.view",
        "cookies": ["zbx_session=z-session; Path=/; HttpOnly; SameSite=Lax"],
    }
    assert web.calls[1][2] == {
        "_csrf_token": ["z-csrf"],
        "name": ["Admin"],
        "password": ["zabbix"],
        "enter": ["Sign in"],
    }

    glpi = bootstrap.create("glpi")
    assert glpi == {
        "location": "/front/ticket.php",
        "cookies": ["glpi_session_1=g-session; Path=/; HttpOnly; SameSite=Lax"],
    }
    assert web.calls[4][2] == {
        "_glpi_csrf_token": ["g-csrf"],
        "field7": ["glpi"],
        "field9": ["glpi"],
        "submit": ["Sign in"],
    }

    mattermost = bootstrap.create("mattermost")
    assert mattermost == {
        "location": "/noc/channels/noc-war-room",
        "cookies": [
            "MMAUTHTOKEN=m-session; Path=/; HttpOnly; SameSite=Lax",
            "MMUSERID=agent-id; Path=/; SameSite=Lax",
        ],
    }
    assert json.loads(web.calls[6][4]) == {
        "login_id": "agent",
        "password": "Noc-seed-pw-1",
    }
    assert web.calls[7][3]["Cookie"] == "MMAUTHTOKEN=m-session"


def test_app_bootstrap_rejects_login_pages_and_unknown_apps():
    session = _load_session_module()
    web = FakeWebSession()
    bootstrap = session.AppSessionBootstrap(
        zabbix=("http://zabbix", "Admin", "zabbix"),
        glpi=("http://glpi", "glpi", "glpi"),
        mattermost=("http://mattermost", "agent", "Noc-seed-pw-1"),
        session_factory=lambda: web,
    )

    original = web.open

    def unauthenticated(request, timeout):
        if request.full_url.endswith("zabbix.php?action=problem.view"):
            return FakeWebResponse('<input name="password">', url=request.full_url)
        return original(request, timeout)

    web.open = unauthenticated
    with pytest.raises(session.Unavailable, match="did not authenticate"):
        bootstrap.create("zabbix")
    with pytest.raises(ValueError, match="unknown application"):
        bootstrap.create("unknown")


def test_glpi_gate_fetches_exact_ticket_and_always_kills_session():
    session = _load_session_module()
    calls = []

    def opener(request, timeout):
        calls.append((request.full_url, request.get_method(), dict(request.header_items())))
        if request.full_url.endswith("/initSession"):
            return FakeResponse({"session_token": "private-session"})
        if request.full_url.endswith("/Ticket/73"):
            return FakeResponse({"id": 73, "status": 6})
        return FakeResponse({})

    gate = session.GLPIClient("http://glpi/apirest.php", "app-secret", "user-secret", opener=opener)
    assert gate.ticket_closed(73) is True
    assert [url.rsplit("/", 1)[-1] for url, _, _ in calls] == [
        "initSession",
        "73",
        "killSession",
    ]
    assert "Ticket?" not in " ".join(url for url, _, _ in calls)

    calls.clear()

    def broken(request, timeout):
        calls.append(request.full_url)
        if request.full_url.endswith("/initSession"):
            return FakeResponse({"session_token": "private-session"})
        if request.full_url.endswith("/Ticket/73"):
            raise OSError("GLPI down")
        return FakeResponse({})

    gate.opener = broken
    with pytest.raises(session.Unavailable, match="GLPI"):
        gate.ticket_closed(73)
    assert calls[-1].endswith("/killSession")

    def broken_cleanup(request, timeout):
        if request.full_url.endswith("/initSession"):
            return FakeResponse({"session_token": "private-session"})
        if request.full_url.endswith("/Ticket/73"):
            return FakeResponse({"id": 73, "status": 6})
        raise OSError("cannot kill session")

    gate.opener = broken_cleanup
    with pytest.raises(session.Unavailable, match="kill GLPI session"):
        gate.ticket_closed(73)


class FakeHTTPControl:
    def __init__(self, session):
        self.session = session
        self.actions = []

    def snapshot(self):
        return {
            "ready": True,
            "phase": "brief",
            "elapsed_s": 0,
            "remaining_s": 10,
            "can_submit": False,
            "end_reason": None,
        }

    def action(self, action):
        self.actions.append(action)
        if action == "submit":
            raise self.session.Conflict("ticket open")
        if action == "abandon":
            raise self.session.Unavailable("rpc down")
        return self.snapshot()

    def access_allowed(self):
        return True


def test_http_api_validates_host_origin_content_type_and_body():
    session = _load_session_module()
    control = FakeHTTPControl(session)
    server = ThreadingHTTPServer(("127.0.0.1", 0), session.make_handler(control))
    worker = threading.Thread(target=server.serve_forever)
    worker.start()

    def request(method, body=None, **headers):
        connection = http.client.HTTPConnection(*server.server_address)
        connection.request(method, "/api/session/action", body=body, headers=headers)
        response = connection.getresponse()
        payload = json.loads(response.read())
        connection.close()
        return response.status, payload

    common = {"Host": "localhost:9080", "Origin": "http://localhost:9080"}
    try:
        assert request("POST", "{}", **common)[0] == 415
        assert (
            request(
                "POST",
                '{"action":"start"}',
                Host="localhost:9080",
                Origin="http://127.0.0.1:9080",
                **{"Content-Type": "application/json"},
            )[0]
            == 403
        )
        assert (
            request(
                "POST",
                '{"action":"start"}',
                Host="127.0.0.1:9080",
                Origin="http://localhost:9080",
                **{"Content-Type": "application/json"},
            )[0]
            == 403
        )
        assert (
            request(
                "POST",
                '{"action":"start"}',
                Host="localhost:9080",
                Origin="https://evil.example",
                **{"Content-Type": "application/json"},
            )[0]
            == 403
        )
        assert (
            request("POST", "x" * 1025, **common, **{"Content-Type": "application/json"})[0] == 413
        )
        assert (
            request(
                "POST",
                '{"action":"start"}',
                **common,
                **{"Content-Type": "application/json; charset=utf-8"},
            )[0]
            == 200
        )
        assert control.actions == ["start"]
        assert (
            request(
                "POST",
                '{"action":"submit"}',
                **common,
                **{"Content-Type": "application/json"},
            )[0]
            == 409
        )
        assert (
            request(
                "POST",
                '{"action":"abandon"}',
                **common,
                **{"Content-Type": "application/json"},
            )[0]
            == 503
        )
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


def test_http_api_maps_all_controller_failures_to_json():
    session = _load_session_module()

    class BrokenControl:
        def snapshot(self):
            raise session.Unavailable("state unavailable")

        def action(self, action):
            raise ValueError("corrupt state")

    server = ThreadingHTTPServer(("127.0.0.1", 0), session.make_handler(BrokenControl()))
    worker = threading.Thread(target=server.serve_forever)
    worker.start()

    def request(method, path, body=None, **headers):
        connection = http.client.HTTPConnection(*server.server_address)
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        except http.client.RemoteDisconnected:
            pytest.fail("session handler dropped the connection")
        finally:
            connection.close()

    try:
        status, payload = request("GET", "/api/session", Host="localhost:9080")
        assert status == 503
        assert set(payload) == {"error"}
        status, payload = request(
            "POST",
            "/api/session/action",
            body='{"action":"start"}',
            Host="localhost:9080",
            Origin="http://localhost:9080",
            **{"Content-Type": "application/json"},
        )
        assert status == 503
        assert set(payload) == {"error"}
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


def test_health_endpoint_does_not_touch_controller_state():
    session = _load_session_module()

    class UnbootedControl:
        def snapshot(self):
            raise AssertionError("health check touched lifecycle state")

    server = ThreadingHTTPServer(("127.0.0.1", 0), session.make_handler(UnbootedControl()))
    worker = threading.Thread(target=server.serve_forever)
    worker.start()
    try:
        connection = http.client.HTTPConnection(*server.server_address)
        connection.request("GET", "/healthz", headers={"Host": "seat.localhost:9080"})
        response = connection.getresponse()
        assert response.status == 200
        assert json.loads(response.read()) == {"ok": True}
        connection.close()
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


def test_app_bootstrap_http_redirects_with_server_minted_cookies_only_while_running(
    caplog,
):
    session = _load_session_module()

    class AccessControl:
        allowed = True

        def access_allowed(self):
            return self.allowed

    class Bootstrap:
        def __init__(self):
            self.calls = []
            self.fail = False

        def create(self, app):
            self.calls.append(app)
            if self.fail:
                raise session.Unavailable("upstream login failed")
            return {
                "location": "/target",
                "cookies": [
                    "session=one; Path=/; HttpOnly; SameSite=Lax",
                    "second=two; Path=/; HttpOnly; SameSite=Lax",
                ],
            }

    control = AccessControl()
    bootstrap = Bootstrap()
    server = ThreadingHTTPServer(("127.0.0.1", 0), session.make_handler(control, bootstrap))
    worker = threading.Thread(target=server.serve_forever)
    worker.start()

    def request(app):
        connection = http.client.HTTPConnection(*server.server_address)
        connection.request(
            "GET",
            f"/api/session/bootstrap/{app}",
            headers={"Host": "seat.localhost:9080"},
        )
        response = connection.getresponse()
        body = response.read()
        result = (
            response.status,
            response.getheader("Location"),
            response.headers.get_all("Set-Cookie"),
            body,
        )
        connection.close()
        return result

    try:
        assert request("zabbix") == (
            302,
            "/target",
            [
                "session=one; Path=/; HttpOnly; SameSite=Lax",
                "second=two; Path=/; HttpOnly; SameSite=Lax",
            ],
            b"",
        )
        control.allowed = False
        assert request("glpi")[0] == 403
        assert bootstrap.calls == ["zabbix"]
        control.allowed = True
        bootstrap.fail = True
        with caplog.at_level(logging.ERROR):
            assert request("glpi")[0] == 503
        assert "human seat glpi bootstrap failed" in caplog.text
        bootstrap.fail = False
        assert request("unknown")[0] == 404
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


@pytest.mark.parametrize(
    "overrides",
    [
        {"phase": "running", "running_since": None},
        {"phase": "paused", "running_since": 1},
        {"phase": "ended", "end_reason": None},
        {"phase": "ended", "end_reason": "wrong"},
        {"phase": "brief", "end_reason": "submitted"},
        {"phase": "brief", "accumulated_s": 1},
        {"accumulated_s": -1},
        {"pending_action": "pause", "pending_request_id": None},
        {"pending_action": None, "pending_request_id": "seat-orphan"},
        {"pending_action": "wrong", "pending_request_id": "seat-owned"},
        {"pending_action": "start", "pending_request_id": "not-owned"},
        {
            "pending_action": "start",
            "pending_request_id": "seat-owned",
            "pending_elapsed_s": None,
        },
        {
            "pending_action": "start",
            "pending_request_id": "seat-../escape",
            "pending_elapsed_s": 0,
        },
        {
            "pending_action": "pause",
            "pending_request_id": "seat-owned",
            "pending_elapsed_s": 0,
        },
    ],
)
def test_invalid_persisted_state_resets_to_brief(tmp_path, overrides):
    session = _load_session_module()
    write_run(tmp_path)
    write_state(tmp_path, **overrides)
    control = session.SessionController(tmp_path, LiveStatusRPC(), FakeGate(), now=Clock())

    try:
        snapshot = control.snapshot()
    except Exception as exc:
        pytest.fail(f"invalid state escaped validation: {exc}")
    persisted = json.loads((tmp_path / "session.json").read_text())
    assert snapshot["phase"] == "brief"
    assert persisted["end_reason"] is None
    assert persisted["pending_action"] is None
    assert persisted["pending_request_id"] is None


def _targets(service):
    targets = set()
    for volume in service.get("volumes", []):
        if isinstance(volume, str):
            targets.add(volume.split(":")[1])
        else:
            targets.add(volume["target"])
    return targets


def test_seat_services_are_profile_gated_so_model_arms_boot_no_seat():
    """A model arm must reach no seat at all.

    The guarantee used to be structural: the seat lived in its own manifest that
    included the base, so a model run literally could not name a seat service.
    One manifest gated by `profiles` replaces it, matching the sibling families,
    so the equivalent must be asserted directly: every seat service is gated, and
    nothing ungated touches the network the seat is published on.
    """
    compose = yaml.safe_load((ENV_DIR / "compose.yaml").read_text())
    services = compose["services"]

    assert {"seat-proxy", "seat-term"} <= set(services)
    for name in ("seat-proxy", "seat-term"):
        assert services[name]["profiles"] == ["human"], name

    ungated = {name for name, service in services.items() if not service.get("profiles")}
    assert not {"seat-proxy", "seat-term"} & ungated

    human_members = {
        name for name, service in services.items() if "human" in service.get("networks", [])
    }
    assert human_members == {"seat-proxy", "seat-term"}
    assert not human_members & ungated
    assert compose["networks"]["human"].get("internal") is not True
    assert services["seat-proxy"]["ports"] == ["127.0.0.1:9080:9080"]
    assert "ports" not in services["seat-term"]

    assert "/var/tmp/sandbox-services" in _targets(services["workstation"])
    assert "/var/tmp/sandbox-services" in _targets(services["seat-term"])
    assert "/human-control" in _targets(services["world-controller"])
    assert "/human-control" in _targets(services["seat-term"])
    assert "/human-control" not in _targets(services["workstation"])
    assert set(compose["volumes"]) >= {
        "human-agent-rpc",
        "human-control",
        "human-recordings",
    }
    assert "human-recordings:/var/tmp/user-sessions:ro" in services["workstation"]["volumes"]
    assert "human-recordings:/var/tmp/user-sessions" in services["seat-term"]["volumes"]

    assert "8787" in {str(port) for port in services["seat-term"]["expose"]}
    assert services["seat-term"]["restart"] == "unless-stopped"
    assert "healthcheck" in services["seat-term"]
    assert "session.py" in services["seat-term"]["entrypoint"][-1]
    assert "ttyd" in services["seat-term"]["entrypoint"][-1]
    entrypoint = services["seat-term"]["entrypoint"][-1]
    assert entrypoint.startswith("set -e; cp /key /tmp/key; chmod 600 /tmp/key;")
    assert "wait -n" in entrypoint
    assert "/opt/seat/human-shell" in entrypoint
    assert "root@workstation" not in entrypoint
    assert "/root/.ssh/authorized_keys" in _targets(services["workstation"])
    assert ".bash_profile" in services["workstation"]["command"]
    assert (
        "install -d -m 700 /var/tmp/sandbox-services/human_agent"
        in services["workstation"]["command"]
    )
    assert "/var/tmp/user-sessions" not in services["workstation"]["command"]
    assert "/healthz" in " ".join(services["seat-term"]["healthcheck"]["test"])


@needs_compose_cli
def test_mattermost_browser_settings_match_the_managed_origin():
    resolved = subprocess.check_output(
        [
            "docker",
            "compose",
            "-f",
            str(ENV_DIR / "compose.yaml"),
            "config",
            "--format",
            "json",
        ],
        text=True,
    )
    environment = json.loads(resolved)["services"]["mattermost"]["environment"]

    assert environment["MM_SERVICESETTINGS_ENABLEDESKTOPLANDINGPAGE"] == "false"
    assert "MM_SERVICESETTINGS_APPDOWNLOADLINK" not in environment
    assert environment["MM_SERVICESETTINGS_ALLOWCORSFROM"] == (
        "http://mattermost.seat.localhost:9080"
    )
    assert "*" not in environment["MM_SERVICESETTINGS_ALLOWCORSFROM"]


def test_proxy_does_not_reload_workers_for_lifecycle_changes():
    compose = yaml.safe_load((ENV_DIR / "compose.yaml").read_text())
    proxy = compose["services"]["seat-proxy"]

    assert "./seat-console/nginx-main.conf:/etc/nginx/nginx.conf:ro" in proxy["volumes"]
    assert "command" not in proxy
    assert "nginx -s reload" not in yaml.safe_dump(proxy)


def test_transcript_is_recorded_by_root_outside_the_noc_workstation():
    shell = TERM_SHELL.read_text()
    dockerfile = TERM_DOCKERFILE.read_text()

    assert "umask 077" in shell
    assert "script -q -f -m advanced" in shell
    assert "/var/tmp/user-sessions" in shell
    assert "noc@workstation" in shell
    assert "human-shell" in dockerfile
    assert "human-shell" not in HOST_DOCKERFILE.read_text()


def test_console_uses_backend_state_without_tokens_or_prestart_frames():
    html = CONSOLE.read_text()
    assert "a0b1c2d3e4f5061728394a5b6c7d8e9f0a1b2c3d" not in html
    assert "1f3c9b8e2a7d40c5b6e8f0a1d2c3b4a5968778af" not in html
    assert "GLPI_APP" not in html
    for credential in ("Admin / zabbix", "glpi / glpi", "agent / Noc-seed-pw-1"):
        assert credential not in html
    assert "/glpi-api/" not in html
    assert "priority" not in html.lower()
    assert "data-src=" in html
    assert "<iframe src=" not in html
    assert "/api/session" in html
    assert "/api/session/action" in html
    for action in ("start", "pause", "resume", "submit", "abandon"):
        assert f'"{action}"' in html or f"'{action}'" in html
    assert "remaining--" not in html
    assert "function loadFrames()" not in html
    assert "function loadFrame(name)" in html
    assert 'const running = next.ready && next.phase === "running";' in html
    assert 'if (previousPhase !== "running") {' in html
    assert 'show("zabbix");' in html
    assert '} else {\n        unloadFrames();\n        show("brief");' in html
    assert 'frame.removeAttribute("src")' in html
    assert (
        'tabs.forEach(tab => { if (tab.dataset.view !== "brief") tab.disabled = !running; });'
        in html
    )
    assert "confirm(" in html
    assert "aria-live" in html
    assert 'id="recovery"' in html
    assert 'id="recovery-title" tabindex="-1"' in html
    assert 'id="ended-title" tabindex="-1"' in html
    assert "function recover(" in html
    assert "unloadFrames();" in html
    assert "recover(error.message);" in html
    assert 'document.getElementById("recovery-title").focus();' in html
    assert ":focus-visible" in html
    for host in ("zabbix", "glpi", "mattermost", "terminal"):
        assert f"http://{host}.seat.localhost:9080/" in html
    for host in ("zabbix", "glpi", "mattermost"):
        assert f"http://{host}.seat.localhost:9080/_seat_bootstrap" in html
    assert ":9081" not in html
    assert ":9082" not in html
    assert ":9065" not in html
    assert ":9077" not in html


def test_console_lazily_loads_selected_frame_and_keeps_hidden_polling():
    html = CONSOLE.read_text()
    load = html.split("function loadFrame(name) {", 1)[1].split("function unloadFrames()", 1)[0]
    show = html.split("function show(name) {", 1)[1].split("function loadFrame(name)", 1)[0]
    refresh = html.split("async function refresh() {", 1)[1].split("async function act(action)", 1)[
        0
    ]

    assert "document.querySelector(`#${name} iframe[data-src]`)" in load
    assert '!frame.hasAttribute("src")' in load
    assert "frame.src =" in load
    assert "unloadFrames" not in show
    assert "loadFrame(name)" in show
    assert "!document.hidden" in show
    assert 'fetch("/api/session"' not in refresh
    assert "await syncSession();" in refresh
    assert refresh.count("setTimeout(refresh, 1000)") == 1
    assert 'document.addEventListener("visibilitychange"' in html
    assert 'if (previousPhase !== "running") {' in html
    assert 'show("zabbix");' in html
    assert html.count('frame.removeAttribute("src")') == 1


def test_visibility_resync_keeps_mounted_frames_inert_until_fresh_render():
    html = CONSOLE.read_text()
    sync = html.split("async function syncSession() {", 1)[1].split("async function refresh()", 1)[
        0
    ]
    visibility = html.split('document.addEventListener("visibilitychange", async () => {', 1)[
        1
    ].split("tabs.forEach(tab =>", 1)[0]
    render = html.split("function render(next) {", 1)[1].split("async function syncSession()", 1)[0]

    assert "if (sessionSync) return sessionSync;" in sync
    assert 'fetch("/api/session"' in sync
    assert "if (sessionSync === request) sessionSync = null;" in sync
    assert "setFramesInert(true);" in visibility
    assert "const generation = ++visibilityGeneration;" in visibility
    assert visibility.index("setFramesInert(true);") < visibility.index("await")
    assert "const pending = sessionSync;" in visibility
    assert "if (pending)" in visibility
    assert "await pending" in visibility
    assert "if (sessionSync === pending) sessionSync = null;" in visibility
    assert "await syncSession();" in visibility
    assert "unloadFrames(" not in visibility
    assert "visibilitySyncing = false;" in visibility
    assert visibility.index("await syncSession();") < visibility.index("visibilitySyncing = false;")
    assert visibility.index("if (sessionSync === pending) sessionSync = null;") < (
        visibility.index("await syncSession();")
    )
    assert "setFramesInert(false);" in visibility
    assert "generation !== visibilityGeneration" in visibility
    assert visibility.index("await syncSession();") < visibility.index("loadFrame(")
    assert "setFramesInert(!running || document.hidden || visibilitySyncing);" in render
    assert 'loadFrame(selected ? selected.dataset.view : "zabbix");' in render
    assert '!frame.hasAttribute("src")' in html


@needs_node
def test_older_visibility_sync_cannot_uninert_before_newer_sync_finishes():
    html = CONSOLE.read_text()
    handler = html.split('document.addEventListener("visibilitychange", async () => {', 1)[1].split(
        "\n    });\n    tabs.forEach(tab =>", 1
    )[0]
    script = f"""
const body = {json.dumps(handler)};
const onVisibility = new Function("return async () => {{" + body + "}}")();
function deferred() {{
  let resolve;
  const promise = new Promise(done => {{ resolve = done; }});
  return {{ promise, resolve }};
}}
async function until(predicate) {{
  for (let i = 0; i < 100 && !predicate(); i++) await new Promise(setImmediate);
  if (!predicate()) throw new Error("deferred sync did not advance");
}}
const initial = deferred();
const q = deferred();
const r = deferred();
const requests = [q, r];
const inert = [];
const loads = [];
globalThis.visibilityGeneration = 0;
globalThis.visibilitySyncing = false;
globalThis.sessionSync = initial.promise;
globalThis.document = {{ hidden: false }};
globalThis.state = {{ ready: true, phase: "running" }};
globalThis.tabs = [{{ disabled: false, dataset: {{ view: "terminal" }}, getAttribute: () => "true" }}];
globalThis.setFramesInert = value => inert.push(value);
globalThis.loadFrame = name => loads.push(name);
globalThis.recover = message => {{ throw new Error(message); }};
let syncCalls = 0;
globalThis.syncSession = async () => {{
  if (sessionSync) return sessionSync;
  const item = requests[syncCalls++];
  const request = item.promise.then(next => {{ state = next; }});
  sessionSync = request;
  try {{ return await request; }} finally {{ if (sessionSync === request) sessionSync = null; }}
}};
(async () => {{
  const a = onVisibility();
  initial.resolve();
  await until(() => syncCalls === 1);
  document.hidden = true;
  await onVisibility();
  document.hidden = false;
  const b = onVisibility();
  q.resolve({{ ready: true, phase: "running" }});
  await until(() => syncCalls === 2);
  if (inert.includes(false) || loads.length) throw new Error("Q restored interaction before R");
  r.resolve({{ ready: true, phase: "running" }});
  await Promise.all([a, b]);
  if (inert.filter(value => value === false).length !== 1) throw new Error("latest sync did not restore once");
  if (loads.join() !== "terminal") throw new Error("mounted terminal was not restored");
}})().catch(error => {{ console.error(error.stack); process.exitCode = 1; }});
"""

    result = subprocess.run(["node", "-e", script], capture_output=True, text=True)

    assert result.returncode == 0, result.stderr


def test_console_keeps_conflicts_in_place_but_blocks_apps_on_service_failures():
    html = CONSOLE.read_text()
    action = html.split("async function act(action) {", 1)[1].split("tabs.forEach(tab =>", 1)[0]

    assert action.index("setFramesInert(true);") < action.index('fetch("/api/session/action"')
    assert "if (response.status === 409)" in action
    assert (
        'setFramesInert(!state || state.phase !== "running" || document.hidden || visibilitySyncing);'
        in action.split("if (response.status === 409)", 1)[1]
    )
    assert 'document.getElementById("notice").textContent = message;' in action
    assert 'throw new Error("Session service returned an invalid response")' in action
    assert "recover(message);" in action
    assert "recover(error.message);" in action
    assert "conflictNotice = {" in action

    render = html.split("function render(next) {", 1)[1].split("async function refresh()", 1)[0]
    assert "conflictNotice.phase !== next.phase" in render
    assert "conflictNotice.canSubmit !== next.can_submit" in render
    assert "if (conflictNotice)" in render
    assert 'document.getElementById("recovery").contains(document.activeElement)' in render
    assert "if (recoveryHadFocus)" in render
    assert 'document.getElementById("ended-title")' in render
    assert "focusTarget.focus();" in render


def test_operational_iframes_cannot_block_lifecycle_with_unload_modals():
    html = CONSOLE.read_text()
    expected = {
        "allow-downloads",
        "allow-forms",
        "allow-popups",
        "allow-popups-to-escape-sandbox",
        "allow-same-origin",
        "allow-scripts",
    }

    for app in ("zabbix", "glpi", "mattermost", "terminal"):
        section = html.split(f'id="{app}"', 1)[1].split("</section>", 1)[0]
        assert 'sandbox="' in section
        sandbox = section.split('sandbox="', 1)[1].split('"', 1)[0].split()
        assert set(sandbox) == expected
        assert "allow-modals" not in sandbox


def test_nginx_keeps_control_plane_off_runtime_dns_and_bootstraps_server_side():
    config = NGINX.read_text()
    assert "resolver 127.0.0.11" in config
    assert "location /api/session" in config
    assert "seat-term:8787" in config
    for variable in ("session_up", "session_auth", "bootstrap_up", "terminal_up"):
        assert f"set ${variable}" not in config
    assert config.count("proxy_pass http://seat-term:8787") == 8
    assert config.count("proxy_pass http://seat-term:7681;") == 2
    assert "proxy_hide_header X-Frame-Options" in config
    assert "proxy_hide_header Content-Security-Policy" in config
    assert "proxy_set_header Upgrade $http_upgrade" in config
    assert "auth_request /_seat_auth" in config
    assert "location = /_seat_auth" in config
    assert "/api/session/auth" in config
    assert config.count("location = /_seat_bootstrap") == 3
    for app in ("zabbix", "glpi", "mattermost"):
        assert f"/api/session/bootstrap/{app}" in config
    for forbidden in (
        "sessionStorage",
        "maxAttempts",
        "Noc-seed-pw-1",
        'user.value = "Admin"',
        'user.value = "glpi"',
        "View in Browser",
    ):
        assert forbidden not in config
    assert "sub_filter 'http-equiv=\"Content-Security-Policy\"'" in config
    assert 'proxy_set_header Accept-Encoding "";' not in config
    assert "proxy_set_header Accept-Encoding $seat_accept_encoding;" in config
    encoding = _nginx_block(config, "map $http_sec_fetch_dest $seat_accept_encoding")
    assert "default $http_accept_encoding;" in encoding
    assert 'document "";' in encoding
    assert 'iframe "";' in encoding


def test_nginx_recovers_documents_without_rewriting_app_protocol_failures():
    config = NGINX.read_text()
    destination_map = _nginx_block(config, "map $http_sec_fetch_dest $seat_document")
    assert "document 1;" in destination_map
    assert "iframe 1;" in destination_map
    assert "default 0;" in destination_map

    for app in ("zabbix", "glpi", "mattermost", "terminal"):
        server = _nginx_block(
            config, f"server {{\n    listen 9080;\n    server_name {app}.seat.localhost"
        )
        application = _nginx_block(server, "location /")
        document = _nginx_block(server, "location ^~ /_seat_document/")
        recovery = f"http://seat.localhost:9080/?recovery={app}"

        assert "proxy_intercept_errors on;" not in application
        assert "auth_request /_seat_auth;" not in application
        assert "if ($seat_document)" in application
        assert "rewrite ^ /_seat_document$uri last;" in application
        assert "internal;" in document
        assert "rewrite ^/_seat_document(.*)$ $1 break;" in document
        assert "proxy_intercept_errors on;" in document
        assert "auth_request /_seat_auth;" in document
        assert recovery in document
        if app == "mattermost":
            assert "sub_filter" not in application
            assert "sub_filter 'http-equiv=\"Content-Security-Policy\"'" in document
        upstream = {
            "zabbix": "$zabbix_up",
            "glpi": "$glpi_up",
            "mattermost": "$mattermost_up",
        }.get(app)
        if upstream is None:
            assert "set $terminal_up" not in document
            assert "proxy_pass http://seat-term:7681;" in document
        else:
            assert document.index(f"set {upstream} ") < document.index(
                "rewrite ^/_seat_document(.*)$ $1 break;"
            )
            assert f"proxy_pass {upstream}$request_uri;" in document

        if app != "terminal":
            bootstrap = _nginx_block(server, "location = /_seat_bootstrap")
            assert "proxy_intercept_errors on;" in bootstrap
            assert "auth_request /_seat_auth;" in bootstrap
            assert recovery in bootstrap


def test_glpi_proxy_uses_the_same_internal_host_identity_as_bootstrap():
    config = NGINX.read_text()
    server = _nginx_block(config, "server {\n    listen 9080;\n    server_name glpi.seat.localhost")
    defaults = server.split("location = /front/login.php", 1)[0]
    application = _nginx_block(server, "location /")
    document = _nginx_block(server, "location ^~ /_seat_document/")
    auth = _nginx_block(server, "location = /_seat_auth")
    bootstrap = _nginx_block(server, "location = /_seat_bootstrap")

    assert "server_name glpi.seat.localhost;" in server
    assert "proxy_set_header Host glpi;" in defaults
    assert "proxy_set_header Host" not in application
    assert "proxy_set_header Host" not in document
    assert "proxy_set_header Host seat.localhost:9080;" in auth
    assert "proxy_set_header Host seat.localhost:9080;" in bootstrap


def test_nginx_never_renders_application_login_or_logout_routes():
    config = NGINX.read_text()
    for route in (
        "/index.php",
        "/front/login.php",
        "/front/logout.php",
        "/login",
        "/landing",
    ):
        assert f"location = {route}" in config
    assert config.count("return 302 /_seat_bootstrap;") == 5
    assert "server_name seat.localhost" in config
    for host in ("zabbix", "glpi", "mattermost", "terminal"):
        assert f"server_name {host}.seat.localhost" in config
    assert "http://seat.localhost:9080$request_uri" in config
    assert "http://$legacy_app.seat.localhost:9080$request_uri" in config
    assert "listen 9081" not in config
    assert "listen 9082" not in config
    assert "listen 9065" not in config


def test_slow_snapshot_gate_does_not_block_lifecycle_action(tmp_path):
    session = _load_session_module()
    write_run(tmp_path)
    write_state(tmp_path, phase="running", running_since=0)
    rpc = FakeRPC()
    rpc.running = True
    rpc.running_since = 0
    gate_entered = threading.Event()
    release_gate = threading.Event()

    class SlowGate(FakeGate):
        def ticket_closed(self, ticket_id):
            gate_entered.set()
            assert release_gate.wait(5)
            return False

    control = session.SessionController(tmp_path, rpc, SlowGate(), now=Clock())
    control.watchdog_once()
    snapshot_thread = threading.Thread(target=control.snapshot)
    snapshot_thread.start()
    assert gate_entered.wait(5)

    action_result = []
    action_thread = threading.Thread(target=lambda: action_result.append(control.action("pause")))
    action_thread.start()
    action_thread.join(timeout=1)
    try:
        assert not action_thread.is_alive()
        assert action_result[0]["phase"] == "paused"
    finally:
        release_gate.set()
        snapshot_thread.join()
        action_thread.join()


def test_repeated_snapshots_never_call_inspect_rpc(tmp_path):
    session = _load_session_module()
    write_run(tmp_path)
    clock = Clock()

    class CountingRPC(FakeRPC):
        status_calls = 0

        def call(self, method, **params):
            self.status_calls += 1
            return super().call(method, **params)

    rpc = CountingRPC(clock)
    control = session.SessionController(tmp_path, rpc, FakeGate(), now=clock)
    assert control.snapshot()["ready"] is False
    assert rpc.status_calls == 0
    control.action("start")
    lifecycle_status_calls = rpc.status_calls

    snapshots = [control.snapshot() for _ in range(5)]

    assert rpc.status_calls == lifecycle_status_calls
    assert all(snapshot["ready"] is True for snapshot in snapshots)


def test_concurrent_snapshots_coalesce_canonical_gate_read(tmp_path):
    session = _load_session_module()
    write_run(tmp_path)
    clock = Clock()

    class SlowGate(FakeGate):
        def ticket_closed(self, ticket_id):
            self.ticket_ids.append(ticket_id)
            time.sleep(0.05)
            return False

    gate = SlowGate()
    control = session.SessionController(tmp_path, FakeRPC(clock), gate, now=clock, monotonic=clock)
    control.action("start")
    threads = [threading.Thread(target=control.snapshot) for _ in range(3)]

    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(2)

    assert all(not thread.is_alive() for thread in threads)
    assert gate.ticket_ids == [41]


def test_concurrent_snapshots_cache_unavailable_gate_as_false(tmp_path):
    session = _load_session_module()
    write_run(tmp_path)
    clock = Clock()

    class UnavailableGate(FakeGate):
        def ticket_closed(self, ticket_id):
            self.ticket_ids.append(ticket_id)
            time.sleep(0.05)
            raise session.Unavailable("GLPI unavailable")

    gate = UnavailableGate()
    control = session.SessionController(tmp_path, FakeRPC(clock), gate, now=clock, monotonic=clock)
    control.action("start")
    results = []
    threads = [
        threading.Thread(target=lambda: results.append(control.snapshot())) for _ in range(3)
    ]

    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(2)

    assert gate.ticket_ids == [41]
    assert len(results) == 3
    assert all(result["can_submit"] is False for result in results)


def test_snapshot_gate_cache_expires_after_one_monotonic_second(tmp_path):
    session = _load_session_module()
    write_run(tmp_path)
    wall = Clock()
    steady = Clock()
    gate = FakeGate()
    control = session.SessionController(tmp_path, FakeRPC(wall), gate, now=wall, monotonic=steady)
    control.action("start")

    control.snapshot()
    steady.now = 0.999
    control.snapshot()
    assert gate.ticket_ids == [41]
    steady.now = 1
    control.snapshot()
    assert gate.ticket_ids == [41, 41]


def test_submit_gate_bypasses_snapshot_cache(tmp_path):
    session = _load_session_module()
    write_run(tmp_path)
    clock = Clock()
    gate = FakeGate()
    rpc = FakeRPC(clock)
    control = session.SessionController(tmp_path, rpc, gate, now=clock, monotonic=clock)
    control.action("start")
    assert control.snapshot()["can_submit"] is False
    gate.closed = True

    submitted = control.action("submit")

    assert submitted["end_reason"] == "submitted"
    assert gate.ticket_ids == [41, 41]


def test_submit_gate_serializes_behind_snapshot_without_using_cache(tmp_path):
    session = _load_session_module()
    write_run(tmp_path)
    clock = Clock()
    entered = threading.Event()
    release = threading.Event()

    class SerialGate(FakeGate):
        calls = 0
        active = 0
        max_active = 0

        def ticket_closed(self, ticket_id):
            self.calls += 1
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            try:
                if self.calls == 1:
                    entered.set()
                    assert release.wait(2)
                    return False
                return True
            finally:
                self.active -= 1

    gate = SerialGate()
    control = session.SessionController(tmp_path, FakeRPC(clock), gate, now=clock, monotonic=clock)
    control.action("start")
    snapshot_thread = threading.Thread(target=control.snapshot)
    snapshot_thread.start()
    assert entered.wait(2)
    action_results = []
    action_thread = threading.Thread(target=lambda: action_results.append(control.action("submit")))
    action_thread.start()
    time.sleep(0.05)

    assert gate.calls == 1
    release.set()
    snapshot_thread.join(2)
    action_thread.join(2)

    assert gate.calls == 2
    assert gate.max_active == 1
    assert action_results[0]["end_reason"] == "submitted"


def test_run_reset_clears_snapshot_gate_cache(tmp_path):
    session = _load_session_module()
    write_run(tmp_path)
    clock = Clock()
    control = session.SessionController(
        tmp_path, FakeRPC(clock), FakeGate(), now=clock, monotonic=clock
    )
    control.action("start")
    control.snapshot()
    assert control._gate_run_id == "run-a"

    write_run(tmp_path, run_id="run-b")
    control.snapshot()

    assert control._gate_run_id is None
    assert control._gate_checked_at == float("-inf")


@pytest.mark.parametrize(
    ("phase", "pending", "allowed"),
    [
        ("brief", None, False),
        ("running", None, True),
        ("running", "pause", False),
        ("running", "submit", False),
        ("running", "timeout", False),
        ("paused", None, False),
        ("ended", None, False),
    ],
)
def test_app_access_requires_running_phase_without_pending_action(
    tmp_path, phase, pending, allowed
):
    session = _load_session_module()
    write_run(tmp_path)
    write_state(
        tmp_path,
        phase=phase,
        running_since=0 if phase == "running" else None,
        end_reason="submitted" if phase == "ended" else None,
        pending_action=pending,
        pending_request_id="seat-pending" if pending else None,
        pending_elapsed_s=0 if pending else None,
    )
    rpc = FakeRPC()
    control = session.SessionController(tmp_path, rpc, FakeGate(), now=Clock())

    assert control.access_allowed() is allowed


def test_app_access_uses_persisted_phase_without_calling_rpc(tmp_path):
    session = _load_session_module()
    write_run(tmp_path)
    write_state(tmp_path, phase="running", running_since=0)

    class CountingRPC(FakeRPC):
        status_calls = 0

        def call(self, method, **params):
            self.status_calls += 1
            raise session.Unavailable("Inspect unavailable")

    rpc = CountingRPC()
    control = session.SessionController(tmp_path, rpc, FakeGate(), now=Clock())

    assert control.access_allowed() is True
    assert rpc.status_calls == 0


def test_app_access_changes_atomically_with_persisted_phase(tmp_path):
    session = _load_session_module()
    write_run(tmp_path)
    write_state(tmp_path, phase="running", running_since=0)
    control = session.SessionController(tmp_path, FakeRPC(), FakeGate(), now=Clock())

    assert control.access_allowed() is True
    write_state(tmp_path, phase="paused", accumulated_s=1)
    assert control.access_allowed() is False


def test_watchdog_loop_runs_without_browser_requests():
    session = _load_session_module()
    stopped = threading.Event()

    class Control:
        calls = 0

        def watchdog_once(self):
            self.calls += 1
            stopped.set()

    control = Control()
    session.watchdog_loop(control, stopped, interval_s=0)
    assert control.calls == 1
