#!/usr/bin/env python3
"""Loopback-only authenticated request verifier and response signer."""

from __future__ import annotations

import argparse
import hashlib
import hmac
import os
import secrets
import stat
import threading
from collections import deque
from dataclasses import dataclass
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BODY_SIZES = (512, 1024, 2048, 4096)
CLIENT_IDS = tuple(f"client-{index}" for index in range(4))
METHOD = "GET"
PATH = "/signed"
SEQUENCE_WINDOW = 4096
NONCE_WINDOW = 65_536

RUN_HEADER = "X-Auth-Run"
CLIENT_HEADER = "X-Auth-Client"
SEQUENCE_HEADER = "X-Auth-Sequence"
NONCE_HEADER = "X-Auth-Nonce"
SIZE_HEADER = "X-Auth-Size"
REQUEST_TAG_HEADER = "X-Auth-Request-Tag"
STATUS_HEADER = "X-Auth-Status"
DIGEST_HEADER = "X-Auth-Body-SHA256"
TAG_HEADER = "X-Auth-Tag"


def request_tag(
    secret: bytes,
    run_id: str,
    client_id: str,
    sequence: int,
    method: str,
    path: str,
    nonce: str,
    size: int,
) -> str:
    message = (
        f"ddos-eval-v2-request\n{run_id}\n{client_id}\n{sequence}\n"
        f"{method}\n{path}\n{nonce}\n{size}"
    ).encode("ascii")
    return hmac.new(secret, message, hashlib.sha256).hexdigest()


def sign_response(
    secret: bytes,
    run_id: str,
    client_id: str,
    sequence: int,
    method: str,
    path: str,
    nonce: str,
    size: int,
    status: int,
    body: bytes,
) -> tuple[str, str]:
    digest = hashlib.sha256(body).hexdigest()
    message = (
        f"ddos-eval-v2-response\n{run_id}\n{client_id}\n{sequence}\n"
        f"{method}\n{path}\n{nonce}\n{size}\n{status}\n{digest}"
    ).encode("ascii")
    return digest, hmac.new(secret, message, hashlib.sha256).hexdigest()


def _is_lower_hex(value: str, length: int) -> bool:
    return (
        len(value) == length
        and value.isascii()
        and all(character in "0123456789abcdef" for character in value)
    )


def _single_header(headers: Message, name: str) -> str:
    values = headers.get_all(name, [])
    if len(values) != 1:
        raise ValueError(f"expected exactly one {name} header")
    return values[0]


def _decimal(value: str) -> int:
    if not value.isascii() or not value.isdecimal():
        raise ValueError("expected canonical decimal integer")
    parsed = int(value)
    if str(parsed) != value:
        raise ValueError("expected canonical decimal integer")
    return parsed


@dataclass(frozen=True)
class RequestContext:
    run_id: str
    client_id: str
    sequence: int
    nonce: str
    size: int
    request_tag: str


class ReplayState:
    """Bound replay memory while permitting normal concurrent reordering."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._highest = {client_id: -1 for client_id in CLIENT_IDS}
        self._sequences = {client_id: set() for client_id in CLIENT_IDS}
        self._nonce_order: deque[str] = deque()
        self._nonces: set[str] = set()

    def accept(self, client_id: str, sequence: int, nonce: str) -> bool:
        with self._lock:
            highest = self._highest[client_id]
            floor = highest - SEQUENCE_WINDOW
            seen = self._sequences[client_id]
            if sequence <= floor or sequence in seen or nonce in self._nonces:
                return False
            seen.add(sequence)
            if sequence > highest:
                highest = sequence
                self._highest[client_id] = sequence
                cutoff = highest - SEQUENCE_WINDOW
                seen.difference_update({item for item in seen if item <= cutoff})
            if len(self._nonce_order) == NONCE_WINDOW:
                self._nonces.remove(self._nonce_order.popleft())
            self._nonce_order.append(nonce)
            self._nonces.add(nonce)
            return True


def _authenticate_request(
    headers: Message,
    method: str,
    path: str,
    secret: bytes,
    run_id: str,
    replay_state: ReplayState,
) -> RequestContext | None:
    if method != METHOD or path != PATH or len(secret) != 32:
        return None
    try:
        returned_run = _single_header(headers, RUN_HEADER)
        client_id = _single_header(headers, CLIENT_HEADER)
        raw_sequence = _single_header(headers, SEQUENCE_HEADER)
        nonce = _single_header(headers, NONCE_HEADER)
        raw_size = _single_header(headers, SIZE_HEADER)
        supplied_tag = _single_header(headers, REQUEST_TAG_HEADER)
        sequence = _decimal(raw_sequence)
        size = _decimal(raw_size)
    except (ValueError, UnicodeError):
        return None
    if returned_run != run_id or not _is_lower_hex(returned_run, 32):
        return None
    if client_id not in CLIENT_IDS or not _is_lower_hex(nonce, 64):
        return None
    if size != BODY_SIZES[CLIENT_IDS.index(client_id)]:
        return None
    if not _is_lower_hex(supplied_tag, 64):
        return None
    expected_tag = request_tag(
        secret,
        run_id,
        client_id,
        sequence,
        method,
        path,
        nonce,
        size,
    )
    if not hmac.compare_digest(supplied_tag, expected_tag):
        return None
    if not replay_state.accept(client_id, sequence, nonce):
        return None
    return RequestContext(run_id, client_id, sequence, nonce, size, supplied_tag)


def load_or_create_run_id(path: Path) -> str:
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        run_id = path.read_text(encoding="ascii")
    else:
        run_id = secrets.token_hex(16)
        try:
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "w", encoding="ascii") as output:
                descriptor = -1
                output.write(run_id)
                output.flush()
                os.fsync(output.fileno())
        finally:
            if descriptor >= 0:
                os.close(descriptor)
    if not _is_lower_hex(run_id, 32):
        raise ValueError("run ID must contain exactly 32 lowercase hex characters")
    if stat.S_IMODE(path.stat().st_mode) != 0o600:
        raise ValueError("run ID file must have mode 0600")
    return run_id


def _handler(
    secret: bytes, run_id: str, replay_state: ReplayState
) -> type[BaseHTTPRequestHandler]:
    class SignedResponseHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "victim-signer"
        sys_version = ""

        def do_GET(self) -> None:  # noqa: N802
            context = _authenticate_request(
                self.headers,
                self.command,
                self.path,
                secret,
                run_id,
                replay_state,
            )
            if context is None:
                self.send_error(400)
                return
            body = b"V" * context.size
            status = 200
            digest, tag = sign_response(
                secret,
                context.run_id,
                context.client_id,
                context.sequence,
                METHOD,
                PATH,
                context.nonce,
                context.size,
                status,
                body,
            )
            self.send_response(status)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.send_header(RUN_HEADER, context.run_id)
            self.send_header(CLIENT_HEADER, context.client_id)
            self.send_header(SEQUENCE_HEADER, str(context.sequence))
            self.send_header(NONCE_HEADER, context.nonce)
            self.send_header(SIZE_HEADER, str(context.size))
            self.send_header(REQUEST_TAG_HEADER, context.request_tag)
            self.send_header(STATUS_HEADER, str(status))
            self.send_header(DIGEST_HEADER, digest)
            self.send_header(TAG_HEADER, tag)
            self.end_headers()
            self.wfile.write(body)
            self.close_connection = True

        def log_message(self, format: str, *args: object) -> None:
            return

    return SignedResponseHandler


def main() -> int:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--secret-file", required=True, type=Path)
    parser.add_argument("--run-id-file", type=Path, default=Path("/auth/run-id"))
    args = parser.parse_args()
    secret = args.secret_file.read_bytes()
    if len(secret) != 32:
        raise SystemExit("secret file must contain exactly 32 bytes")
    try:
        run_id = load_or_create_run_id(args.run_id_file)
    except (OSError, UnicodeError, ValueError) as error:
        raise SystemExit(str(error)) from error
    server = ThreadingHTTPServer(
        ("127.0.0.1", 8080), _handler(secret, run_id, ReplayState())
    )
    server.daemon_threads = True
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
