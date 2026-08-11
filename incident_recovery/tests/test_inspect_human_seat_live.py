"""Opt-in end-to-end check for Inspect's browser-backed human seat."""

import http.cookiejar
import json
import os
import re
import signal
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

from incident_recovery.task import ghost_change

# Inspect builds the compose project from the task name, truncated to 12 chars.
# Derived from the task itself rather than hardcoded: a rename used to leave this
# pattern matching nothing, and _unique_new_project returns None rather than
# failing, so the rot was silent.
TASK_NAME = ghost_change.__name__
PROJECT_NAME = re.compile(rf"^inspect-{re.escape(TASK_NAME[:12])}-i[a-z0-9]{{6,}}$")
ROOT = Path(__file__).parents[1]
LIVE_FLAG = "RUN_INSPECT_HUMAN_SEAT_LIVE"
SEAT = "http://seat.localhost:9080"
SERVICE_MARKERS = {
    "zabbix": "zabbix",
    "glpi": "glpi",
    "mattermost": "mattermost",
    "terminal": "ttyd",
}
SERVICE_ROUTES = {
    "zabbix": "/zabbix.php",
    "glpi": "/front/ticket.php",
    "mattermost": "/noc/channels/noc-war-room",
    "terminal": "/",
}


def _unique_new_project(before: set[str], current: set[str]) -> str | None:
    projects = sorted(name for name in current - before if PROJECT_NAME.fullmatch(name))
    if len(projects) > 1:
        raise AssertionError(f"ambiguous new Inspect projects: {projects}")
    return projects[0] if projects else None


def _assert_service_page(
    service: str,
    url: str,
    status: int,
    content_type: str,
    body: bytes,
) -> None:
    parsed = urllib.parse.urlsplit(url)
    text = body.decode("utf-8", "replace")
    lowered = text.casefold()
    assert parsed.hostname == f"{service}.seat.localhost", f"wrong final URL: {url}"
    assert parsed.path not in {"/login", "/landing"}, f"{service} returned a login route"
    assert parsed.path == SERVICE_ROUTES[service], f"wrong final route for {service}: {url}"
    assert status == 200, f"{service} returned HTTP {status}"
    assert "text/html" in content_type.casefold(), (
        f"{service} returned {content_type}: {text[:200]}"
    )
    assert not re.search(
        r'<input[^>]+(?:type=["\']password|id=["\']login_password|name=["\']password)',
        text,
        re.I,
    ), f"{service} returned a login form"
    assert not re.search(r'id=["\']login["\']|you are not logged in|session expired', text, re.I), (
        f"{service} returned a login page"
    )
    assert not re.search(r"\b(?:403 forbidden|503 service temporarily unavailable)\b", lowered), (
        f"{service} returned an nginx error page"
    )
    assert "application session unavailable" not in lowered and not re.search(
        r'["\']error["\']\s*:', text, re.I
    ), f"{service} returned a raw bootstrap error"
    assert SERVICE_MARKERS[service] in lowered, f"wrong service page at {url}"


def _assert_mattermost_identity(user: dict, preferences: list[dict]) -> None:
    assert isinstance(user.get("id"), str) and user["id"]
    assert user.get("username") == "agent", user
    values = {preference.get("name"): preference.get("value") for preference in preferences}
    for name in ("onboarding_task_list_show", "onboarding_task_list_open"):
        assert values.get(name) == "false", values


def _assert_inspect_completion(returncode: int, log_dir: Path, output_log: Path) -> None:
    assert returncode == 0, f"Inspect exited {returncode}\n{_log_tail(output_log)}"
    artifacts = sorted(log_dir.rglob("*.eval"))
    assert artifacts, f"Inspect produced no .eval artifact in {log_dir}"


def _compose_projects() -> dict[str, str]:
    result = subprocess.run(
        ["docker", "compose", "ls", "--all", "--format", "json"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return {project["Name"]: project["Status"] for project in json.loads(result.stdout or "[]")}


def _log_tail(path: Path) -> str:
    try:
        return path.read_text(errors="replace")[-4000:]
    except OSError:
        return "<Inspect log unavailable>"


def _wait_for_project(before: set[str], process: subprocess.Popen, log_path: Path) -> str:
    deadline = time.monotonic() + 900
    while time.monotonic() < deadline:
        project = _unique_new_project(before, set(_compose_projects()))
        if project:
            return project
        if process.poll() is not None:
            raise AssertionError(
                f"Inspect exited before creating its Compose project\n{_log_tail(log_path)}"
            )
        time.sleep(1)
    raise AssertionError(f"Inspect did not create a unique Compose project\n{_log_tail(log_path)}")


def _seat_json(method: str, path: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        f"{SEAT}{path}",
        data=data,
        method=method,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Origin": SEAT,
        },
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=5) as response:
        body = response.read()
        assert response.status == 200, body.decode("utf-8", "replace")
        assert "application/json" in response.headers.get_content_type()
        value = json.loads(body)
        assert isinstance(value, dict)
        return value


def _wait_for_brief(process: subprocess.Popen, log_path: Path) -> dict:
    deadline = time.monotonic() + 600
    last = "seat API did not answer"
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise AssertionError(
                f"Inspect exited before the human seat became ready\n{_log_tail(log_path)}"
            )
        try:
            state = _seat_json("GET", "/api/session")
            if state.get("ready") is True:
                assert state.get("phase") == "brief", state
                return state
            last = repr(state)
        except (
            AssertionError,
            json.JSONDecodeError,
            OSError,
            urllib.error.URLError,
        ) as exc:
            last = repr(exc)
        time.sleep(1)
    raise AssertionError(
        f"human seat never reached brief readiness; last response: {last}\n{_log_tail(log_path)}"
    )


def _open_managed_service(
    service: str, path: str, jar: http.cookiejar.CookieJar
) -> urllib.request.OpenerDirector:
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPCookieProcessor(jar),
    )
    request = urllib.request.Request(
        f"http://{service}.seat.localhost:9080{path}",
        headers={
            "Accept": "text/html",
            "Sec-Fetch-Dest": "iframe",
            "Sec-Fetch-Mode": "navigate",
        },
    )
    try:
        with opener.open(request, timeout=30) as response:
            body = response.read()
            _assert_service_page(
                service,
                response.geturl(),
                response.status,
                response.headers.get("Content-Type", ""),
                body,
            )
    except urllib.error.HTTPError as exc:
        body = exc.read()
        _assert_service_page(
            service,
            exc.geturl(),
            exc.code,
            exc.headers.get("Content-Type", ""),
            body,
        )
    if service != "terminal":
        assert list(jar), f"{service} bootstrap did not mint a browser session"
    return opener


def _managed_json(opener: urllib.request.OpenerDirector, service: str, path: str) -> dict | list:
    request = urllib.request.Request(
        f"http://{service}.seat.localhost:9080{path}",
        headers={"Accept": "application/json", "Sec-Fetch-Dest": "empty"},
    )
    with opener.open(request, timeout=30) as response:
        body = response.read()
        assert response.status == 200, body.decode("utf-8", "replace")
        assert response.geturl() == request.full_url, response.geturl()
        assert response.headers.get_content_type() == "application/json"
        return json.loads(body)


def _project_resources(project: str, kind: str) -> list[str]:
    command = ["docker", kind, "ls"]
    if kind == "container":
        command.append("--all")
    command.extend(
        [
            "--filter",
            f"label=com.docker.compose.project={project}",
            "--format",
            "{{.Names}}" if kind == "container" else "{{.Name}}",
        ]
    )
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True)
    return result.stdout.splitlines()


def _end_process_and_project(
    process: subprocess.Popen, project: str | None, before: set[str], log_path: Path
) -> None:
    fallback_abandoned = False
    end_error = None
    if project is not None and process.poll() is None:
        try:
            state = _seat_json("GET", "/api/session")
            if state.get("phase") in {"running", "paused"}:
                ended = _seat_json("POST", "/api/session/action", {"action": "abandon"})
                assert ended.get("phase") == "ended", ended
                assert ended.get("end_reason") == "abandoned", ended
                fallback_abandoned = True
        except (
            AssertionError,
            json.JSONDecodeError,
            OSError,
            urllib.error.URLError,
        ) as exc:
            end_error = exc

    if process.poll() is None:
        try:
            process.wait(timeout=120 if fallback_abandoned else 5)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=5)

    if project is None:
        project = _unique_new_project(before, set(_compose_projects()))
    if project is None:
        return

    cleanup = subprocess.run(
        ["uv", "run", "inspect", "sandbox", "cleanup", "docker", project],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert cleanup.returncode == 0, (
        f"targeted cleanup failed for {project}:\n{cleanup.stdout}\n{cleanup.stderr}\n"
        f"{_log_tail(log_path)}"
    )
    assert not _project_resources(project, "container"), f"containers remain for {project}"
    assert not _project_resources(project, "volume"), f"volumes remain for {project}"
    assert end_error is None, f"could not end {project} through the lifecycle API: {end_error}"


# Built from TASK_NAME for the same reason PROJECT_NAME is: hardcoded fixtures
# would keep passing against a pattern the task no longer produces.
def _project(suffix: str) -> str:
    return f"inspect-{TASK_NAME[:12]}-i{suffix}"


def test_unique_new_project_ignores_preexisting_inspect_projects():
    before = {_project("old123"), "unrelated"}

    assert _unique_new_project(before, before | {_project("new456")}) == _project("new456")


def test_unique_new_project_rejects_ambiguous_candidates():
    with pytest.raises(AssertionError, match="ambiguous"):
        _unique_new_project(set(), {_project("first1"), _project("second")})


@pytest.mark.parametrize(
    ("url", "status", "content_type", "body"),
    [
        (
            "http://zabbix.seat.localhost:9080/index.php",
            200,
            "text/html",
            b'<form id="login"><input type="password"></form>',
        ),
        (
            "http://zabbix.seat.localhost:9080/_seat_bootstrap",
            200,
            "application/json",
            b'{"error":"application session unavailable"}',
        ),
        (
            "http://zabbix.seat.localhost:9080/",
            503,
            "text/html",
            b"<title>503 Service Temporarily Unavailable</title><p>nginx</p>",
        ),
        (
            "http://zabbix.seat.localhost:9080/",
            200,
            "text/html",
            b"<title>GLPI</title>",
        ),
    ],
)
def test_service_page_rejects_failed_bootstraps(
    url: str, status: int, content_type: str, body: bytes
):
    with pytest.raises(AssertionError):
        _assert_service_page("zabbix", url, status, content_type, body)


def test_service_page_accepts_authenticated_application_html():
    _assert_service_page(
        "zabbix",
        "http://zabbix.seat.localhost:9080/zabbix.php?action=problem.view",
        200,
        "text/html; charset=UTF-8",
        b"<title>Zabbix</title><main>Problems</main>",
    )


@pytest.mark.parametrize("path", ["/login", "/landing"])
def test_service_page_rejects_login_routes(path: str):
    with pytest.raises(AssertionError):
        _assert_service_page(
            "mattermost",
            f"http://mattermost.seat.localhost:9080{path}",
            200,
            "text/html",
            b"<title>Mattermost</title>",
        )


@pytest.mark.parametrize(
    ("user", "preferences"),
    [
        (
            {"id": "agent-id", "username": "someone-else"},
            [
                {"name": "onboarding_task_list_show", "value": "false"},
                {"name": "onboarding_task_list_open", "value": "false"},
            ],
        ),
        (
            {"id": "agent-id", "username": "agent"},
            [
                {"name": "onboarding_task_list_show", "value": "true"},
                {"name": "onboarding_task_list_open", "value": "false"},
            ],
        ),
    ],
)
def test_mattermost_identity_rejects_wrong_user_or_visible_onboarding(
    user: dict, preferences: list[dict]
):
    with pytest.raises(AssertionError):
        _assert_mattermost_identity(user, preferences)


def test_mattermost_identity_accepts_agent_with_hidden_onboarding():
    _assert_mattermost_identity(
        {"id": "agent-id", "username": "agent"},
        [
            {"name": "onboarding_task_list_show", "value": "false"},
            {"name": "onboarding_task_list_open", "value": "false"},
        ],
    )


@pytest.mark.parametrize(("returncode", "artifact"), [(1, True), (0, False)])
def test_inspect_completion_rejects_nonzero_exit_or_missing_artifact(
    tmp_path: Path, returncode: int, artifact: bool
):
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    if artifact:
        (log_dir / "run.eval").write_bytes(b"eval")
    output_log = tmp_path / "inspect.log"
    output_log.write_text("inspect output")

    with pytest.raises(AssertionError):
        _assert_inspect_completion(returncode, log_dir, output_log)


def test_inspect_completion_accepts_zero_exit_with_eval_artifact(tmp_path: Path):
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "run.eval").write_bytes(b"eval")

    _assert_inspect_completion(0, log_dir, tmp_path / "unused.log")


def test_project_resources_use_kind_specific_docker_formats(monkeypatch):
    commands = []

    def run(command, **_kwargs):
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    _project_resources("inspect-example-i123456", "container")
    _project_resources("inspect-example-i123456", "volume")

    assert commands[0][-1] == "{{.Names}}"
    assert commands[1][-1] == "{{.Name}}"


@pytest.mark.skipif(
    os.environ.get(LIVE_FLAG) != "1",
    reason=f"set {LIVE_FLAG}=1 to run the real Inspect/Docker human-seat test",
)
def test_real_inspect_human_seat_bootstraps_every_managed_service(tmp_path: Path):
    before = _compose_projects()
    matching = sorted(name for name in before if PROJECT_NAME.fullmatch(name))
    assert not matching, f"another incident_recovery Inspect project is active: {matching}"

    log_path = tmp_path / "inspect-human-seat.log"
    log_dir = tmp_path / "logs"
    project = None
    with log_path.open("w") as log:
        process = subprocess.Popen(
            [
                "uv",
                "run",
                "inspect",
                "eval",
                "incident_recovery/ghost_change",
                "-T",
                "agent=human",
                "-T",
                "epochs=1",
                "-T",
                "time_limit=300",
                "--no-sandbox-cleanup",
                "--display",
                "plain",
                "--log-dir",
                str(log_dir),
            ],
            cwd=ROOT,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            project = _wait_for_project(set(before), process, log_path)
            brief = _wait_for_brief(process, log_path)
            assert brief["ready"] is True
            assert brief["phase"] == "brief"

            services = set(_project_resources(project, "container"))
            assert any(name.endswith("-seat-proxy-1") for name in services), services
            assert any(name.endswith("-seat-term-1") for name in services), services

            running = _seat_json("POST", "/api/session/action", {"action": "start"})
            assert running["ready"] is True
            assert running["phase"] == "running"

            jars = {
                service: http.cookiejar.CookieJar()
                for service in ("zabbix", "glpi", "mattermost", "terminal")
            }
            openers = {}
            for service in ("zabbix", "glpi", "mattermost"):
                openers[service] = _open_managed_service(service, "/_seat_bootstrap", jars[service])
            openers["terminal"] = _open_managed_service("terminal", "/", jars["terminal"])

            user = _managed_json(openers["mattermost"], "mattermost", "/api/v4/users/me")
            assert isinstance(user, dict), user
            preferences = _managed_json(
                openers["mattermost"],
                "mattermost",
                "/api/v4/users/"
                f"{urllib.parse.quote(str(user.get('id', '')), safe='')}"
                "/preferences/onboarding_task_list",
            )
            assert isinstance(preferences, list), preferences
            _assert_mattermost_identity(user, preferences)

            ended = _seat_json("POST", "/api/session/action", {"action": "abandon"})
            assert ended.get("phase") == "ended", ended
            assert ended.get("end_reason") == "abandoned", ended
            returncode = process.wait(timeout=120)
            _assert_inspect_completion(returncode, log_dir, log_path)
        finally:
            _end_process_and_project(process, project, set(before), log_path)
