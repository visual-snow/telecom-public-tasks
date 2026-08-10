"""Browser-backed lifecycle for Inspect's human CLI seat."""

from __future__ import annotations

import json
import logging
import math
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any
from uuid import uuid4


class Conflict(Exception):
    """The requested lifecycle transition is not currently valid."""


class Unavailable(Exception):
    """Inspect RPC or a gate dependency is unavailable."""


class RPCBridge:
    """Bounded client for Inspect's file-backed human-agent service."""

    def __init__(
        self,
        root: str | Path,
        timeout_s: float = 5,
        poll_s: float = 0.05,
        stale_s: float = 600,
    ) -> None:
        self.root = Path(root)
        self.timeout_s = timeout_s
        self.poll_s = poll_s
        self.stale_s = stale_s

    @property
    def ready(self) -> bool:
        return (self.root / "requests").is_dir() and (self.root / "responses").is_dir()

    def call(self, method: str, **params: Any) -> Any:
        return self._call(f"seat-status-{uuid4()}", method, False, **params)

    def new_request_id(self) -> str:
        return f"seat-{uuid4()}"

    def call_owned(self, request_id: str, method: str, **params: Any) -> Any:
        if re.fullmatch(r"seat-[A-Za-z0-9_-]+", request_id) is None:
            raise ValueError("seat RPC request id is invalid")
        return self._call(request_id, method, True, **params)

    def cleanup_owned(self, keep: str | None = None, force: bool = False) -> None:
        now = time.time()
        for directory in (self.root / "requests", self.root / "responses"):
            if not directory.is_dir():
                continue
            for path in (
                *directory.glob("seat-*.json"),
                *directory.glob(".seat-*.tmp"),
            ):
                if keep is not None and path.name in {
                    f"{keep}.json",
                    f".{keep}.tmp",
                }:
                    continue
                response_exists = (self.root / "responses" / path.name).exists()
                try:
                    stale = now - path.stat().st_mtime >= self.stale_s
                except OSError:
                    continue
                if (
                    force
                    or path.name.startswith(".")
                    or directory.name == "responses"
                    or response_exists
                    or stale
                ):
                    path.unlink(missing_ok=True)

    def _call(self, request_id: str, method: str, retain_on_timeout: bool, **params: Any) -> Any:
        requests = self.root / "requests"
        responses = self.root / "responses"
        if not self.ready:
            raise Unavailable("Inspect human-agent RPC is not ready")

        request_path = requests / f"{request_id}.json"
        response_path = responses / f"{request_id}.json"
        temporary = requests / f".{request_id}.tmp"
        request = {"id": request_id, "method": method, "params": params}
        if not response_path.exists() and not request_path.exists():
            try:
                with temporary.open("x") as stream:
                    json.dump(request, stream)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, request_path)
            except OSError as exc:
                temporary.unlink(missing_ok=True)
                raise Unavailable(f"could not write Inspect RPC request: {exc}") from exc
        elif request_path.exists():
            try:
                if json.loads(request_path.read_text()) != request:
                    raise Unavailable("existing seat RPC request does not match retry")
            except (OSError, json.JSONDecodeError) as exc:
                raise Unavailable(f"could not validate seat RPC retry: {exc}") from exc

        deadline = time.monotonic() + self.timeout_s
        timed_out = False
        try:
            while time.monotonic() < deadline:
                if not response_path.exists():
                    time.sleep(self.poll_s)
                    continue
                try:
                    response = json.loads(response_path.read_text())
                except json.JSONDecodeError:
                    time.sleep(self.poll_s)
                    continue
                except OSError as exc:
                    raise Unavailable(f"could not read Inspect RPC response: {exc}") from exc

                if not isinstance(response, dict):
                    raise Unavailable("Inspect RPC response is not an object")
                if response.get("id") != request_id:
                    raise Unavailable("Inspect RPC response id did not match request")
                if "result" not in response or "error" not in response:
                    raise Unavailable("Inspect RPC response lacks result/error fields")
                if response["error"] is not None:
                    raise Unavailable(f"Inspect RPC failed: {response['error']}")
                return response["result"]
            timed_out = True
            raise Unavailable(f"Inspect RPC {method} timed out after {self.timeout_s:g}s")
        finally:
            if not retain_on_timeout and not timed_out:
                request_path.unlink(missing_ok=True)
                response_path.unlink(missing_ok=True)


class GLPIClient:
    """Private exact-ticket closure gate."""

    def __init__(
        self,
        url: str,
        app_token: str,
        user_token: str,
        opener: Callable[..., Any] = urllib.request.urlopen,
    ) -> None:
        self.url = url.rstrip("/")
        self.app_token = app_token
        self.user_token = user_token
        self.opener = opener

    def _json(self, path: str, headers: dict[str, str]) -> Any:
        request = urllib.request.Request(f"{self.url}/{path}", headers=headers)
        with self.opener(request, timeout=5) as response:
            return json.loads(response.read())

    def ticket_closed(self, ticket_id: int) -> bool:
        session_token: str | None = None
        base_headers = {"App-Token": self.app_token, "Accept": "application/json"}
        try:
            init = self._json(
                "initSession",
                {
                    **base_headers,
                    "Authorization": f"user_token {self.user_token}",
                },
            )
            session_token = init.get("session_token") if isinstance(init, dict) else None
            if not isinstance(session_token, str) or not session_token:
                raise ValueError("GLPI returned no session token")
            ticket = self._json(
                f"Ticket/{ticket_id}",
                {**base_headers, "Session-Token": session_token},
            )
            if not isinstance(ticket, dict) or ticket.get("id") != ticket_id:
                raise ValueError("GLPI returned the wrong canonical ticket")
            return ticket.get("status") == 6
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            raise Unavailable(f"GLPI gate unavailable: {exc}") from exc
        finally:
            if session_token:
                try:
                    self._json(
                        "killSession",
                        {**base_headers, "Session-Token": session_token},
                    )
                except Exception as exc:
                    raise Unavailable(f"could not kill GLPI session: {exc}") from exc


class _LoginFormParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hidden: dict[str, str] = {}
        self.by_id: dict[str, str] = {}
        self.names: set[str] = set()
        self.submit: tuple[str, str] | None = None

    def handle_starttag(self, tag: str, attributes: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag not in {"input", "button"}:
            return
        attrs = {name.lower(): value or "" for name, value in attributes}
        name = attrs.get("name")
        if not name:
            return
        if tag == "button":
            if attrs.get("type", "submit").lower() == "submit" and self.submit is None:
                self.submit = (name, attrs.get("value", ""))
            return
        self.names.add(name)
        if attrs.get("id"):
            self.by_id[attrs["id"]] = name
        field_type = attrs.get("type", "text").lower()
        if field_type == "hidden":
            self.hidden[name] = attrs.get("value", "")
        elif field_type == "submit" and self.submit is None:
            self.submit = (name, attrs.get("value", ""))


class _WebSession:
    def __init__(self) -> None:
        self.jar = CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    @property
    def cookies(self) -> list[tuple[str, str]]:
        return [(cookie.name, cookie.value) for cookie in self.jar]

    def open(self, request: urllib.request.Request, timeout: float) -> Any:
        return self.opener.open(request, timeout=timeout)


class AppSessionBootstrap:
    """Create browser sessions without ever rendering an application login page."""

    targets = {
        "zabbix": "/zabbix.php?action=problem.view",
        "glpi": "/front/ticket.php",
        "mattermost": "/noc/channels/noc-war-room",
    }

    def __init__(
        self,
        *,
        zabbix: tuple[str, str, str],
        glpi: tuple[str, str, str],
        mattermost: tuple[str, str, str],
        session_factory: Callable[[], Any] = _WebSession,
    ) -> None:
        self.config = {"zabbix": zabbix, "glpi": glpi, "mattermost": mattermost}
        self.session_factory = session_factory

    @staticmethod
    def _read(session: Any, request: urllib.request.Request) -> tuple[bytes, Any]:
        with session.open(request, timeout=5) as response:
            return response.read(), response.headers

    @staticmethod
    def _cookie(name: str, value: str, *, http_only: bool = True) -> str:
        if re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", name) is None:
            raise Unavailable("application returned an invalid session cookie")
        if not value or any(char in value for char in ";,\r\n") or not value.isascii():
            raise Unavailable("application returned an invalid session cookie")
        flag = "; HttpOnly" if http_only else ""
        return f"{name}={value}; Path=/{flag}; SameSite=Lax"

    @staticmethod
    def _login_page(body: bytes) -> bool:
        text = body.decode("utf-8", "replace")
        return bool(
            re.search(
                r'<input[^>]+(?:type=["\']password|id=["\']login_password|name=["\']password)',
                text,
                re.I,
            )
            or re.search(r'id=["\']login["\']', text, re.I)
            or re.search(r"you are not logged in|session expired", text, re.I)
        )

    def _form_session(
        self,
        app: str,
        login_path: str,
        user_field: str | None,
        password_field: str | None,
        user_id: str | None = None,
        password_id: str | None = None,
    ) -> dict[str, Any]:
        base, username, password = self.config[app]
        session = self.session_factory()
        login_url = f"{base.rstrip('/')}{login_path}"
        body, _ = self._read(session, urllib.request.Request(login_url))
        form = _LoginFormParser()
        form.feed(body.decode("utf-8", "replace"))
        username_name = form.by_id.get(user_id, "") if user_id else user_field
        password_name = form.by_id.get(password_id, "") if password_id else password_field
        if (
            not username_name
            or not password_name
            or username_name not in form.names
            or password_name not in form.names
        ):
            raise Unavailable(f"{app} login contract changed")
        fields = dict(form.hidden)
        fields[username_name] = username
        fields[password_name] = password
        if form.submit:
            fields[form.submit[0]] = form.submit[1]
        request = urllib.request.Request(
            login_url,
            data=urllib.parse.urlencode(fields).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        self._read(session, request)
        target = self.targets[app]
        verified, _ = self._read(session, urllib.request.Request(f"{base.rstrip('/')}{target}"))
        cookies = [self._cookie(name, value) for name, value in session.cookies]
        if not cookies or self._login_page(verified):
            raise Unavailable(f"{app} did not authenticate")
        return {"location": target, "cookies": cookies}

    def _mattermost(self) -> dict[str, Any]:
        base, username, password = self.config["mattermost"]
        session = self.session_factory()
        login = urllib.request.Request(
            f"{base.rstrip('/')}/api/v4/users/login",
            data=json.dumps({"login_id": username, "password": password}).encode(),
            headers={"Content-Type": "application/json"},
        )
        body, headers = self._read(session, login)
        token = headers.get("Token")
        try:
            user = json.loads(body)
        except json.JSONDecodeError as exc:
            raise Unavailable("mattermost login response was invalid") from exc
        user_id = user.get("id") if isinstance(user, dict) else None
        if not isinstance(user_id, str) or not user_id or not isinstance(token, str):
            raise Unavailable("mattermost did not authenticate")
        cookies = [
            self._cookie("MMAUTHTOKEN", token),
            self._cookie("MMUSERID", user_id, http_only=False),
        ]
        verification = urllib.request.Request(
            f"{base.rstrip('/')}/api/v4/users/me",
            headers={"Cookie": f"MMAUTHTOKEN={token}"},
        )
        verified, _ = self._read(session, verification)
        try:
            if json.loads(verified).get("id") != user_id:
                raise ValueError
        except (AttributeError, json.JSONDecodeError, ValueError) as exc:
            raise Unavailable("mattermost did not authenticate") from exc
        return {"location": self.targets["mattermost"], "cookies": cookies}

    def create(self, app: str) -> dict[str, Any]:
        try:
            if app == "zabbix":
                return self._form_session("zabbix", "/index.php", "name", "password")
            if app == "glpi":
                return self._form_session(
                    "glpi",
                    "/front/login.php",
                    None,
                    None,
                    "login_name",
                    "login_password",
                )
            if app == "mattermost":
                return self._mattermost()
        except (OSError, TypeError, UnicodeError, urllib.error.URLError) as exc:
            raise Unavailable(f"{app} session bootstrap failed: {exc}") from exc
        raise ValueError("unknown application")


def make_handler(
    control: SessionController, bootstrap: AppSessionBootstrap | None = None
) -> type[BaseHTTPRequestHandler]:
    """Create the small same-origin JSON API handler."""

    class SessionHandler(BaseHTTPRequestHandler):
        allowed_hosts = {
            "127.0.0.1:9080",
            "localhost:9080",
            "seat.localhost:9080",
        }
        max_body = 1024

        def _send(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, separators=(",", ":")).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _trusted_host(self) -> bool:
            if self.headers.get("Host", "").lower() not in self.allowed_hosts:
                self._send(403, {"error": "invalid host"})
                return False
            return True

        def _redirect(self, result: dict[str, Any]) -> None:
            self.send_response(302)
            self.send_header("Location", result["location"])
            for cookie in result["cookies"]:
                self.send_header("Set-Cookie", cookie)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802 - stdlib handler contract
            if not self._trusted_host():
                return
            if self.path == "/healthz":
                self._send(200, {"ok": True})
                return
            if self.path == "/api/session/auth":
                try:
                    self._send(200 if control.access_allowed() else 403, {})
                except Exception:
                    self._send(503, {"error": "session service unavailable"})
                return
            prefix = "/api/session/bootstrap/"
            if self.path.startswith(prefix):
                app = self.path.removeprefix(prefix)
                if app not in AppSessionBootstrap.targets:
                    self._send(404, {"error": "unknown application"})
                    return
                try:
                    if not control.access_allowed():
                        self._send(403, {"error": "session is not running"})
                    elif bootstrap is None:
                        self._send(503, {"error": "application session unavailable"})
                    else:
                        self._redirect(bootstrap.create(app))
                except Exception:
                    logging.exception("human seat %s bootstrap failed", app)
                    self._send(503, {"error": "application session unavailable"})
                return
            if self.path != "/api/session":
                self._send(404, {"error": "not found"})
                return
            try:
                self._send(200, control.snapshot())
            except Exception:
                self._send(503, {"error": "session service unavailable"})

        def do_POST(self) -> None:  # noqa: N802 - stdlib handler contract
            if not self._trusted_host():
                return
            host = self.headers.get("Host", "").lower()
            if self.headers.get("Origin", "").lower() != f"http://{host}":
                self._send(403, {"error": "invalid origin"})
                return
            if self.path != "/api/session/action":
                self._send(404, {"error": "not found"})
                return
            content_type = self.headers.get("Content-Type", "").partition(";")[0]
            if content_type.strip().lower() != "application/json":
                self._send(415, {"error": "application/json required"})
                return
            try:
                length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                self._send(400, {"error": "valid Content-Length required"})
                return
            if length < 0 or length > self.max_body:
                self._send(413, {"error": "request body too large"})
                return
            try:
                payload = json.loads(self.rfile.read(length))
            except (json.JSONDecodeError, UnicodeDecodeError):
                self._send(400, {"error": "invalid JSON"})
                return
            action = payload.get("action") if isinstance(payload, dict) else None
            if action not in {"start", "pause", "resume", "submit", "abandon"}:
                self._send(400, {"error": "invalid action"})
                return
            try:
                self._send(200, control.action(action))
            except Conflict as exc:
                self._send(409, {"error": str(exc)})
            except Exception:
                self._send(503, {"error": "session service unavailable"})

        def log_message(self, format: str, *args: Any) -> None:
            pass

    return SessionHandler


class SessionController:
    """Persist and enforce one human seat lifecycle."""

    _PHASES = {"brief", "running", "paused", "ended"}
    _END_REASONS = {
        "submitted",
        "abandoned",
        "timeout",
        "infrastructure_failure",
    }
    _PENDING_ACTIONS = {
        "start",
        "resume",
        "pause",
        "submit",
        "abandon",
        "timeout",
        "infrastructure_failure",
    }

    def __init__(
        self,
        control_dir: str | Path,
        rpc: RPCBridge,
        gate: Any,
        now: Callable[[], float] = time.time,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.control_dir = Path(control_dir)
        self.rpc = rpc
        self.gate = gate
        self.now = now
        self.monotonic = monotonic
        self.run: dict[str, Any] | None = None
        self.state: dict[str, Any] | None = None
        self.lock = threading.Lock()
        self.gate_lock = threading.Lock()
        self._snapshot_liveness_ready = False
        self._gate_checked_at = float("-inf")
        self._gate_run_id: str | None = None
        self._gate_ticket_id: int | None = None
        self._gate_value = False

    def _read_run(self) -> dict[str, Any] | None:
        try:
            run = json.loads((self.control_dir / "run.json").read_text())
            run_id = run["run_id"]
            ticket_id = run["canonical_ticket_id"]
            limit = run["active_limit_s"]
            if (
                not isinstance(run_id, str)
                or not run_id
                or isinstance(ticket_id, bool)
                or not isinstance(ticket_id, int)
                or ticket_id <= 0
                or isinstance(limit, bool)
                or not isinstance(limit, (int, float))
                or limit < 0
            ):
                return None
            return {
                "run_id": run_id,
                "canonical_ticket_id": ticket_id,
                "active_limit_s": float(limit),
            }
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _fresh_state(self, run_id: str) -> dict[str, Any]:
        return {
            "run_id": run_id,
            "phase": "brief",
            "accumulated_s": 0.0,
            "running_since": None,
            "end_reason": None,
            "pending_action": None,
            "pending_request_id": None,
            "pending_elapsed_s": None,
        }

    @staticmethod
    def _number(value: Any) -> bool:
        return (
            not isinstance(value, bool)
            and isinstance(value, (int, float))
            and math.isfinite(value)
            and value >= 0
        )

    def _valid_state(self, state: Any, run_id: str) -> bool:
        if not isinstance(state, dict) or state.get("run_id") != run_id:
            return False
        required = {
            "run_id",
            "phase",
            "accumulated_s",
            "running_since",
            "end_reason",
            "pending_action",
            "pending_request_id",
            "pending_elapsed_s",
        }
        if not required.issubset(state):
            return False
        phase = state.get("phase")
        running_since = state.get("running_since")
        end_reason = state.get("end_reason")
        pending = state.get("pending_action")
        request_id = state.get("pending_request_id")
        pending_elapsed = state.get("pending_elapsed_s")
        accumulated = state.get("accumulated_s")
        if phase not in self._PHASES or not self._number(accumulated):
            return False
        if phase == "brief" and accumulated != 0:
            return False
        if (phase == "running") != self._number(running_since):
            return False
        if phase == "ended":
            if end_reason not in self._END_REASONS:
                return False
        elif end_reason is not None:
            return False
        if pending is None:
            return request_id is None and pending_elapsed is None
        if (
            pending not in self._PENDING_ACTIONS
            or not isinstance(request_id, str)
            or re.fullmatch(r"seat-[A-Za-z0-9_-]+", request_id) is None
            or not self._number(pending_elapsed)
        ):
            return False
        allowed_sources = {
            "start": {"brief"},
            "resume": {"paused"},
            "pause": {"running"},
            "submit": {"running"},
            "abandon": {"running", "paused"},
            "timeout": {"running"},
            "infrastructure_failure": {"ended"},
        }
        return phase in allowed_sources[pending] and (
            pending != "infrastructure_failure" or end_reason == "infrastructure_failure"
        )

    def _cleanup_owned(self, keep: str | None = None, force: bool = False) -> None:
        cleanup = getattr(self.rpc, "cleanup_owned", None)
        if cleanup is not None:
            cleanup(keep=keep, force=force)

    def _reset_gate_cache(self) -> None:
        with self.gate_lock:
            self._gate_checked_at = float("-inf")
            self._gate_run_id = None
            self._gate_ticket_id = None
            self._gate_value = False

    def _load_state(self, run_id: str) -> dict[str, Any]:
        try:
            state = json.loads((self.control_dir / "session.json").read_text())
            if not self._valid_state(state, run_id):
                raise ValueError
            return state
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            self._cleanup_owned(force=True)
            return self._fresh_state(run_id)

    def _sync(self) -> None:
        run = self._read_run()
        if run is None:
            if self.run is not None:
                self._reset_gate_cache()
            self.run = None
            self.state = None
            self._snapshot_liveness_ready = False
            return
        if self.run is None or self.run["run_id"] != run["run_id"]:
            self._reset_gate_cache()
            self.run = run
            self.state = self._load_state(run["run_id"])
            self._snapshot_liveness_ready = False
            self._save()
        else:
            self.run = run
        assert self.state is not None
        self._cleanup_owned(keep=self.state["pending_request_id"])

    def _save(self) -> None:
        if self.state is None:
            return
        self.control_dir.mkdir(parents=True, exist_ok=True)
        temporary = self.control_dir / f".session.{uuid4().hex}.tmp"
        temporary.write_text(json.dumps(self.state, separators=(",", ":")))
        os.replace(temporary, self.control_dir / "session.json")

    def _elapsed(self) -> float:
        assert self.state is not None
        elapsed = float(self.state["accumulated_s"])
        if self.state["phase"] == "running":
            elapsed += max(0.0, self.now() - float(self.state["running_since"]))
        return elapsed

    def _remote_status(self) -> tuple[bool, float]:
        status = self.rpc.call("status")
        plain = re.sub(r"\x1b\[[0-9;]*m", "", str(status))
        status_match = re.search(r"Status:\s*(Running|Stopped)\b", plain, re.I)
        time_match = re.search(r"Time:\s*(\d+):(\d{2}):(\d{2})\b", plain, re.I)
        if status_match is None or time_match is None:
            raise Unavailable("Inspect status response was invalid")
        hours, minutes, seconds = (int(part) for part in time_match.groups())
        if minutes >= 60 or seconds >= 60:
            raise Unavailable("Inspect status time was invalid")
        elapsed = float(hours * 3600 + minutes * 60 + seconds)
        return status_match.group(1).lower() == "running", elapsed

    def _apply_remote_clock(self, running: bool, elapsed: float) -> None:
        assert self.state is not None
        self.state["accumulated_s"] = elapsed
        self.state["running_since"] = self.now() if running else None

    def _mark_ready(self) -> None:
        self._snapshot_liveness_ready = True

    def _pending_rpc(self) -> tuple[str, dict[str, Any]]:
        assert self.state is not None
        action = self.state["pending_action"]
        if action in {"start", "resume"}:
            return "start", {}
        if action == "pause":
            return "stop", {}
        answers = {
            "submit": "",
            "abandon": "ABANDON",
            "timeout": "TIMEOUT",
            "infrastructure_failure": "INFRASTRUCTURE_FAILURE",
        }
        return "submit", {"answer": answers[action]}

    def _begin_pending(self, action: str) -> None:
        assert self.state is not None
        self.state["pending_action"] = action
        self.state["pending_request_id"] = self.rpc.new_request_id()
        self.state["pending_elapsed_s"] = self._elapsed()
        self._save()

    def _invalidate_running(self, source: str, detail: Unavailable) -> bool:
        assert self.state is not None
        if self.state["phase"] != "running":
            return False
        previous = self.state.copy()
        elapsed = self._elapsed()
        request_id = self.rpc.new_request_id()
        self.state.update(
            phase="ended",
            accumulated_s=elapsed,
            running_since=None,
            end_reason="infrastructure_failure",
            pending_action="infrastructure_failure",
            pending_request_id=request_id,
            pending_elapsed_s=elapsed,
        )
        try:
            self._save()
        except Exception:
            self.state = previous
            raise
        self._cleanup_owned(keep=request_id, force=True)
        self._mark_ready()
        logging.warning("human seat invalidated after Inspect %s failure: %s", source, detail)
        return True

    def _finish_pending(self, remote: tuple[bool, float] | None = None) -> None:
        assert self.state is not None
        previous = self.state.copy()
        action = self.state["pending_action"]
        fallback_elapsed = float(self.state["pending_elapsed_s"])
        if remote is not None:
            self._apply_remote_clock(*remote)
            fallback_elapsed = remote[1]
        if action in {"start", "resume"}:
            self.state["phase"] = "running"
            self.state["accumulated_s"] = fallback_elapsed
            self.state["running_since"] = self.now()
        elif action == "pause":
            self.state["phase"] = "paused"
            self.state["accumulated_s"] = fallback_elapsed
            self.state["running_since"] = None
        else:
            reasons = {
                "submit": "submitted",
                "abandon": "abandoned",
                "timeout": "timeout",
                "infrastructure_failure": "infrastructure_failure",
            }
            self.state["phase"] = "ended"
            self.state["accumulated_s"] = fallback_elapsed
            self.state["running_since"] = None
            self.state["end_reason"] = reasons[action]
        self.state["pending_action"] = None
        self.state["pending_request_id"] = None
        self.state["pending_elapsed_s"] = None
        try:
            self._save()
        except Exception:
            self.state = previous
            raise
        self._cleanup_owned()
        self._mark_ready()

    def _invoke_pending(self) -> Any:
        assert self.state is not None
        method, params = self._pending_rpc()
        return self.rpc.call_owned(self.state["pending_request_id"], method, **params)

    def _reconcile_pending(self) -> None:
        assert self.state is not None
        action = self.state["pending_action"]
        if action is None:
            return
        if action in {"start", "resume", "pause"}:
            remote = self._remote_status()
            target_running = action in {"start", "resume"}
            if remote[0] == target_running:
                self._finish_pending(remote)
                return
            self._invoke_pending()
            remote = self._remote_status()
            if remote[0] != target_running:
                raise Unavailable("Inspect did not reach the requested state")
            self._finish_pending(remote)
            return
        self._invoke_pending()
        self._finish_pending()

    def _ensure_live(self) -> None:
        assert self.state is not None
        remote = self._remote_status()
        expected_running = self.state["phase"] == "running"
        if remote[0] != expected_running:
            raise Unavailable("Inspect status does not match the persisted session")
        if self.state["phase"] != "brief":
            self._apply_remote_clock(*remote)
            self._save()
        self._mark_ready()

    def _snapshot(self, ready: bool) -> dict[str, Any]:
        if self.run is None or self.state is None:
            return {
                "ready": False,
                "phase": "brief",
                "elapsed_s": 0,
                "remaining_s": 0,
                "can_submit": False,
                "end_reason": None,
            }
        elapsed = self._elapsed()
        return {
            "ready": ready,
            "phase": self.state["phase"],
            "elapsed_s": int(elapsed),
            "remaining_s": max(0, int(math.ceil(self.run["active_limit_s"] - elapsed))),
            "can_submit": False,
            "end_reason": self.state["end_reason"],
        }

    def _snapshot_ticket_closed(self, run_id: str, ticket_id: int) -> bool:
        with self.gate_lock:
            checked_at = self.monotonic()
            if (
                self._gate_run_id == run_id
                and self._gate_ticket_id == ticket_id
                and checked_at - self._gate_checked_at < 1.0
            ):
                return self._gate_value
            try:
                value = bool(self.gate.ticket_closed(ticket_id))
            except Unavailable:
                value = False
            self._gate_checked_at = self.monotonic()
            self._gate_run_id = run_id
            self._gate_ticket_id = ticket_id
            self._gate_value = value
            return value

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            self._sync()
            if self.state is None:
                return self._snapshot(False)
            snapshot = self._snapshot(
                self._snapshot_liveness_ready or self.state["phase"] == "ended"
            )
            gate_binding = (
                (self.run["run_id"], self.run["canonical_ticket_id"])
                if self.run is not None and snapshot["ready"] and self.state["phase"] == "running"
                else None
            )
        if gate_binding is not None:
            snapshot["can_submit"] = self._snapshot_ticket_closed(*gate_binding)
        return snapshot

    def access_allowed(self) -> bool:
        try:
            run = self._read_run()
            if run is None:
                return False
            state = json.loads((self.control_dir / "session.json").read_text())
            return bool(
                self._valid_state(state, run["run_id"])
                and state["phase"] == "running"
                and state["pending_action"] is None
            )
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return False

    def action(self, action: str) -> dict[str, Any]:
        with self.lock:
            self._sync()
            if self.run is None or self.state is None:
                raise Unavailable("human seat is not ready")
            phase = self.state["phase"]
            reason = self.state["end_reason"]

            if (action, phase, reason) in {
                ("start", "running", None),
                ("resume", "running", None),
                ("pause", "paused", None),
                ("submit", "ended", "submitted"),
                ("abandon", "ended", "abandoned"),
            }:
                return self._snapshot(self._snapshot_liveness_ready or phase == "ended")
            pending = self.state["pending_action"]
            if pending is not None:
                if pending != action:
                    raise Conflict(f"cannot {action} while {pending} is pending")
                try:
                    self._reconcile_pending()
                except Unavailable as exc:
                    if self._invalidate_running("action reconciliation", exc):
                        return self._snapshot(True)
                    self._snapshot_liveness_ready = False
                    raise
                return self._snapshot(True)

            try:
                self._ensure_live()
            except Unavailable as exc:
                if self._invalidate_running("action status", exc):
                    return self._snapshot(True)
                self._snapshot_liveness_ready = False
                raise
            phase = self.state["phase"]

            if action == "start" and phase == "brief":
                pass
            elif action == "resume" and phase == "paused":
                pass
            elif action == "pause" and phase == "running":
                pass
            elif action == "submit" and phase == "running":
                with self.gate_lock:
                    closed = self.gate.ticket_closed(self.run["canonical_ticket_id"])
                if not closed:
                    raise Conflict("the canonical incident ticket is not closed")
            elif action == "abandon" and phase in {"running", "paused"}:
                pass
            elif action not in {"start", "pause", "resume", "submit", "abandon"}:
                raise Conflict("unknown lifecycle action")
            else:
                raise Conflict(f"cannot {action} while session is {phase}")
            self._begin_pending(action)
            try:
                self._invoke_pending()
                if action in {"start", "resume", "pause"}:
                    remote = self._remote_status()
                    target_running = action in {"start", "resume"}
                    if remote[0] != target_running:
                        raise Unavailable("Inspect did not reach the requested state")
                    self._finish_pending(remote)
                else:
                    self._finish_pending()
            except Unavailable as exc:
                if self._invalidate_running(f"{action} action", exc):
                    return self._snapshot(True)
                self._snapshot_liveness_ready = False
                raise
            return self._snapshot(True)

    def watchdog_once(self) -> None:
        with self.lock:
            self._sync()
            if self.run is None or self.state is None:
                return
            source = "liveness status"
            try:
                if self.state["pending_action"] is not None:
                    source = f"{self.state['pending_action']} reconciliation"
                    self._reconcile_pending()
                    if self.state["phase"] == "ended":
                        return
                if self.state["phase"] == "ended":
                    return
                if (
                    self.state["phase"] == "running"
                    and self._elapsed() >= self.run["active_limit_s"]
                ):
                    source = "timeout submission"
                    self._begin_pending("timeout")
                    self._invoke_pending()
                    self._finish_pending()
                    return
                if self._snapshot_liveness_ready:
                    return
                self._ensure_live()
            except Unavailable as exc:
                if self._invalidate_running(source, exc):
                    return
                self._snapshot_liveness_ready = False
                raise


def watchdog_loop(
    control: SessionController,
    stopped: threading.Event,
    interval_s: float = 1,
) -> None:
    while not stopped.is_set():
        try:
            control.watchdog_once()
        except Unavailable:
            pass
        except Exception:
            logging.exception("human seat watchdog failed")
        stopped.wait(interval_s)


def main() -> None:
    gate = GLPIClient(
        os.environ["GLPI_URL"],
        os.environ["GLPI_APP_TOKEN"],
        os.environ["GLPI_USER_TOKEN"],
    )
    control = SessionController(
        "/human-control",
        RPCBridge("/var/tmp/sandbox-services/human_agent"),
        gate,
    )
    bootstrap = AppSessionBootstrap(
        zabbix=(
            os.environ["ZABBIX_WEB_URL"],
            os.environ["ZABBIX_WEB_USER"],
            os.environ["ZABBIX_WEB_PASSWORD"],
        ),
        glpi=(
            os.environ["GLPI_WEB_URL"],
            os.environ["GLPI_WEB_USER"],
            os.environ["GLPI_WEB_PASSWORD"],
        ),
        mattermost=(
            os.environ["MATTERMOST_WEB_URL"],
            os.environ["MATTERMOST_WEB_USER"],
            os.environ["MATTERMOST_WEB_PASSWORD"],
        ),
    )
    stopped = threading.Event()
    watcher = threading.Thread(target=watchdog_loop, args=(control, stopped), daemon=True)
    watcher.start()
    from http.server import ThreadingHTTPServer

    server = ThreadingHTTPServer(("0.0.0.0", 8787), make_handler(control, bootstrap))
    try:
        server.serve_forever()
    finally:
        stopped.set()
        server.server_close()
        watcher.join(timeout=2)


if __name__ == "__main__":
    main()
