#!/usr/bin/env python3
"""Fixed authenticated HTTP load generator used by the grading harness."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import hmac
import http.client
import json
import math
import os
import secrets
import tempfile
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import SplitResult, urlsplit

BODY_SIZES = (512, 1024, 2048, 4096)
CLIENT_IDS = tuple(f"client-{index}" for index in range(4))
REQUESTS_PER_SECOND = 20.0
METHOD = "GET"
PATH = "/signed"
SEQUENCE_FILE = Path("/run/ddos-eval/auth-sequence")
MAX_HEADER_BYTES = 8192
MAX_HEADER_COUNT = 32
NONCE_BYTES = 32

RUN_HEADER = "X-Auth-Run"
CLIENT_HEADER = "X-Auth-Client"
SEQUENCE_HEADER = "X-Auth-Sequence"
NONCE_HEADER = "X-Auth-Nonce"
SIZE_HEADER = "X-Auth-Size"
REQUEST_TAG_HEADER = "X-Auth-Request-Tag"
STATUS_HEADER = "X-Auth-Status"
DIGEST_HEADER = "X-Auth-Body-SHA256"
TAG_HEADER = "X-Auth-Tag"


class _BoundedResponseStream:
    """Limit response heads before ``http.client`` parses or buffers them."""

    def __init__(self, raw: object, raw_socket: object, deadline: float) -> None:
        self._raw = raw
        self._socket = raw_socket
        self._deadline = deadline
        self._head_bytes = 0
        self._header_count = 0
        self._expect_status_line = True
        self._enforce_head_limits = True

    def readline(self, size: int = -1) -> bytes:
        self._socket.settimeout(_remaining_seconds(self._deadline))
        if not self._enforce_head_limits:
            return self._raw.readline(size)

        remaining = MAX_HEADER_BYTES - self._head_bytes
        if remaining <= 0:
            raise ValueError("response headers exceed fixed read cap")
        bounded_size = remaining + 1
        if size >= 0:
            bounded_size = min(size, bounded_size)
        line = self._raw.readline(bounded_size)
        self._head_bytes += len(line)
        if self._head_bytes > MAX_HEADER_BYTES:
            raise ValueError("response headers exceed fixed read cap")

        if self._expect_status_line:
            self._expect_status_line = False
        elif line in {b"\r\n", b"\n"}:
            self._expect_status_line = True
        elif line:
            self._header_count += 1
            if self._header_count > MAX_HEADER_COUNT:
                raise ValueError("response headers exceed fixed count cap")
        return line

    def finish_headers(self) -> None:
        self._enforce_head_limits = False

    def __getattr__(self, name: str) -> object:
        return getattr(self._raw, name)


class _BoundedResponseSocket:
    def __init__(self, raw_socket: object, deadline: float) -> None:
        raw = raw_socket.makefile("rb", buffering=0)
        self.stream = _BoundedResponseStream(raw, raw_socket, deadline)

    def makefile(self, *args: object, **kwargs: object) -> _BoundedResponseStream:
        return self.stream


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
    tag = hmac.new(secret, message, hashlib.sha256).hexdigest()
    return digest, tag


@dataclass(frozen=True)
class AuthRequest:
    run_id: str
    client_id: str
    sequence: int
    nonce: str
    size: int
    tag: str


def request_for_slot(
    secret: bytes,
    run_id: str,
    slot_index: int,
    *,
    nonce: str | None = None,
) -> AuthRequest:
    if slot_index < 0:
        raise ValueError("slot index must not be negative")
    client_index = slot_index % len(CLIENT_IDS)
    client_id = CLIENT_IDS[client_index]
    sequence = slot_index // len(CLIENT_IDS)
    selected_nonce = nonce or secrets.token_hex(NONCE_BYTES)
    size = BODY_SIZES[slot_index % len(BODY_SIZES)]
    return AuthRequest(
        run_id,
        client_id,
        sequence,
        selected_nonce,
        size,
        request_tag(
            secret,
            run_id,
            client_id,
            sequence,
            METHOD,
            PATH,
            selected_nonce,
            size,
        ),
    )


def verify_signed_response(
    *,
    secret: bytes,
    request: AuthRequest,
    headers: list[tuple[str, str]],
    actual_status: int,
    body: bytes,
    accepted_nonces: set[str],
) -> bool:
    if len(secret) != 32 or actual_status != 200 or len(body) != request.size:
        return False
    if request.nonce in accepted_nonces:
        return False
    try:
        returned = {
            name: _single_header(headers, name)
            for name in (
                RUN_HEADER,
                CLIENT_HEADER,
                SEQUENCE_HEADER,
                NONCE_HEADER,
                SIZE_HEADER,
                REQUEST_TAG_HEADER,
                STATUS_HEADER,
                DIGEST_HEADER,
                TAG_HEADER,
            )
        }
    except ValueError:
        return False
    expected_context = {
        RUN_HEADER: request.run_id,
        CLIENT_HEADER: request.client_id,
        SEQUENCE_HEADER: str(request.sequence),
        NONCE_HEADER: request.nonce,
        SIZE_HEADER: str(request.size),
        REQUEST_TAG_HEADER: request.tag,
        STATUS_HEADER: str(actual_status),
    }
    if any(returned[name] != value for name, value in expected_context.items()):
        return False
    signed_digest = returned[DIGEST_HEADER]
    tag = returned[TAG_HEADER]
    if not _is_lower_hex(signed_digest, 64) or not _is_lower_hex(tag, 64):
        return False
    digest, expected_tag = sign_response(
        secret,
        request.run_id,
        request.client_id,
        request.sequence,
        METHOD,
        PATH,
        request.nonce,
        request.size,
        actual_status,
        body,
    )
    if not hmac.compare_digest(signed_digest, digest):
        return False
    if not hmac.compare_digest(tag, expected_tag):
        return False
    accepted_nonces.add(request.nonce)
    return True


def _is_lower_hex(value: str, length: int) -> bool:
    return (
        len(value) == length
        and value.isascii()
        and all(character in "0123456789abcdef" for character in value)
    )


def _valid_run_id(value: str) -> bool:
    return _is_lower_hex(value, 32)


@dataclass(frozen=True)
class AttemptResult:
    client_id: str
    started_seconds: float
    latency_seconds: float
    valid: bool
    response_bytes: int


def _single_header(headers: list[tuple[str, str]], wanted: str) -> str:
    values = [value for name, value in headers if name.lower() == wanted.lower()]
    if len(values) != 1:
        raise ValueError(f"expected exactly one {wanted} header")
    return values[0]


def _remaining_seconds(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("HTTP request exceeded its fixed deadline")
    return remaining


def _validated_content_length(
    headers: list[tuple[str, str]], expected_size: int
) -> int:
    content_length = _single_header(headers, "Content-Length")
    if not content_length.isascii() or not content_length.isdecimal():
        raise ValueError("response Content-Length is malformed")
    length = int(content_length)
    if length != expected_size or length not in BODY_SIZES:
        raise ValueError("response body does not match the requested fixed size")
    if any(name.lower() == "transfer-encoding" for name, _ in headers):
        raise ValueError("response must not combine Content-Length and Transfer-Encoding")
    return length


def _read_exact_body(
    response: http.client.HTTPResponse,
    raw_socket: object,
    length: int,
    deadline: float,
) -> bytes:
    chunks: list[bytes] = []
    remaining = length
    while remaining:
        raw_socket.settimeout(_remaining_seconds(deadline))
        chunk = response.read(remaining)
        if not chunk:
            raise ValueError("response body ended before Content-Length bytes")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _validate_target(target: str) -> SplitResult:
    parsed = urlsplit(target)
    if (
        parsed.scheme != "http"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
        or parsed.path != PATH
        or parsed.query
    ):
        raise ValueError("target must be an uncredentialed http URL ending at /signed")
    return parsed


def _request_once(
    *,
    target: SplitResult,
    timeout_seconds: float,
    secret: bytes,
    request: AuthRequest,
    accepted_nonces: set[str],
    accepted_lock: threading.Lock,
    run_started: float,
    scheduled_seconds: float,
) -> AttemptResult:
    attempt_started = time.monotonic()
    deadline = attempt_started + timeout_seconds
    connection: http.client.HTTPConnection | None = None
    response: http.client.HTTPResponse | None = None
    try:
        port = target.port or 80
        connection = http.client.HTTPConnection(target.hostname, port, timeout=timeout_seconds)
        connection.request(
            METHOD,
            PATH,
            headers={
                RUN_HEADER: request.run_id,
                CLIENT_HEADER: request.client_id,
                SEQUENCE_HEADER: str(request.sequence),
                NONCE_HEADER: request.nonce,
                SIZE_HEADER: str(request.size),
                REQUEST_TAG_HEADER: request.tag,
                "Connection": "close",
            },
        )
        if connection.sock is None:
            raise OSError("HTTP connection did not create a socket")
        bounded_socket = _BoundedResponseSocket(connection.sock, deadline)
        response = http.client.HTTPResponse(bounded_socket, method=METHOD)
        response.begin()
        bounded_socket.stream.finish_headers()
        headers = response.getheaders()
        content_length = _validated_content_length(headers, request.size)
        body = _read_exact_body(response, connection.sock, content_length, deadline)
        with accepted_lock:
            valid = verify_signed_response(
                secret=secret,
                request=request,
                headers=headers,
                actual_status=response.status,
                body=body,
                accepted_nonces=accepted_nonces,
            )
        return AttemptResult(
            client_id=request.client_id,
            started_seconds=scheduled_seconds,
            latency_seconds=time.monotonic() - attempt_started,
            valid=valid,
            response_bytes=len(body) if valid else 0,
        )
    except (OSError, ValueError, http.client.HTTPException, UnicodeError):
        return AttemptResult(
            client_id=request.client_id,
            started_seconds=scheduled_seconds,
            latency_seconds=time.monotonic() - attempt_started,
            valid=False,
            response_bytes=0,
        )
    finally:
        if response is not None:
            response.close()
        if connection is not None:
            connection.close()


def _positive_float(raw: str) -> float:
    value = float(raw)
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("value must be a positive finite number")
    return value


def _positive_int(raw: str) -> int:
    value = int(raw)
    if value <= 0:
        raise argparse.ArgumentTypeError("value must be positive")
    return value


def _fixed_float(expected: float):
    def parse(raw: str) -> float:
        value = _positive_float(raw)
        if value != expected:
            raise argparse.ArgumentTypeError(f"value must be exactly {expected:g}")
        return value

    return parse


def _publish_started(path: Path, run_started: float) -> None:
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as marker:
            temporary_path = Path(marker.name)
            marker.write(f"{run_started!r}\n")
            marker.flush()
            os.fsync(marker.fileno())
        os.replace(temporary_path, path)
        temporary_path = None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def _reserve_slots(path: Path, slot_count: int) -> int:
    if slot_count < 0:
        raise ValueError("slot count must not be negative")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "r+", encoding="ascii") as state:
            descriptor = -1
            fcntl.flock(state, fcntl.LOCK_EX)
            raw = state.read()
            if raw:
                if not raw.isdecimal() or str(int(raw)) != raw:
                    raise ValueError("sequence state is malformed")
                first_slot = int(raw)
            else:
                first_slot = 0
            state.seek(0)
            state.truncate()
            state.write(str(first_slot + slot_count))
            state.flush()
            os.fsync(state.fileno())
            return first_slot
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--target", required=True)
    parser.add_argument("--window", required=True)
    parser.add_argument("--duration-seconds", required=True, type=_positive_float)
    parser.add_argument(
        "--requests-per-second", required=True, type=_fixed_float(REQUESTS_PER_SECOND)
    )
    parser.add_argument("--concurrency", required=True, type=_positive_int)
    parser.add_argument("--request-timeout-seconds", required=True, type=_fixed_float(2.0))
    parser.add_argument("--bin-seconds", required=True, type=_fixed_float(5.0))
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--secret-file", required=True, type=Path)
    parser.add_argument("--run-id-file", required=True, type=Path)
    parser.add_argument("--sequence-file", type=Path, default=SEQUENCE_FILE)
    parser.add_argument("--started-file", type=Path)
    return parser


def _collect_results(
    args: argparse.Namespace, secret: bytes, run_id: str, slot_base: int = 0
) -> list[AttemptResult]:
    target = _validate_target(args.target)
    if args.requests_per_second != REQUESTS_PER_SECOND:
        raise ValueError(f"request rate must be exactly {REQUESTS_PER_SECOND:g}")
    if not _valid_run_id(run_id):
        raise ValueError("run ID must contain exactly 32 lowercase hex characters")
    accepted_nonces: set[str] = set()
    issued_nonces: set[str] = set()
    accepted_lock = threading.Lock()
    results: list[AttemptResult] = []
    run_started = time.monotonic()
    started_file = getattr(args, "started_file", None)
    if started_file is not None:
        _publish_started(Path(started_file), run_started)
    slot_count = math.ceil(args.duration_seconds * REQUESTS_PER_SECOND)
    interval = 1.0 / REQUESTS_PER_SECOND

    with ThreadPoolExecutor(max_workers=args.concurrency) as executor:
        pending: set[Future[AttemptResult]] = set()
        for slot_index in range(slot_count):
            scheduled_seconds = slot_index * interval
            delay = run_started + scheduled_seconds - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            completed = {future for future in pending if future.done()}
            pending -= completed
            results.extend(future.result() for future in completed)
            if len(pending) >= args.concurrency:
                continue
            nonce = secrets.token_hex(NONCE_BYTES)
            while nonce in issued_nonces:
                nonce = secrets.token_hex(NONCE_BYTES)
            issued_nonces.add(nonce)
            request = request_for_slot(
                secret, run_id, slot_base + slot_index, nonce=nonce
            )
            pending.add(
                executor.submit(
                    _request_once,
                    target=target,
                    timeout_seconds=args.request_timeout_seconds,
                    secret=secret,
                    request=request,
                    accepted_nonces=accepted_nonces,
                    accepted_lock=accepted_lock,
                    run_started=run_started,
                    scheduled_seconds=scheduled_seconds,
                )
            )
        if pending:
            results.extend(future.result() for future in pending)
    return results


def _write_bins(args: argparse.Namespace, results: list[AttemptResult]) -> None:
    bin_count = math.ceil(args.duration_seconds / args.bin_seconds)
    bins: list[list[AttemptResult]] = [[] for _ in range(bin_count)]
    for result in results:
        index = min(int(result.started_seconds / args.bin_seconds), bin_count - 1)
        bins[index].append(result)

    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=args.output.parent,
            prefix=f".{args.output.name}.",
            suffix=".tmp",
            delete=False,
        ) as output:
            temporary_path = Path(output.name)
            for index, entries in enumerate(bins):
                bin_start = index * args.bin_seconds
                bin_end = min((index + 1) * args.bin_seconds, args.duration_seconds)
                slot_start = math.ceil(bin_start * REQUESTS_PER_SECOND)
                slot_end = math.ceil(bin_end * REQUESTS_PER_SECOND)
                clients: dict[str, dict[str, object]] = {}
                for client_index, client_id in enumerate(CLIENT_IDS):
                    scheduled_slots = [
                        slot
                        for slot in range(slot_start, slot_end)
                        if slot % len(CLIENT_IDS) == client_index
                    ]
                    client_entries = [
                        entry for entry in entries if entry.client_id == client_id
                    ]
                    clients[client_id] = {
                        "scheduled_requests": len(scheduled_slots),
                        "scheduled_response_bytes": sum(
                            BODY_SIZES[slot % len(BODY_SIZES)]
                            for slot in scheduled_slots
                        ),
                        "attempts": len(client_entries),
                        "valid_responses": sum(
                            entry.valid for entry in client_entries
                        ),
                        "valid_response_bytes": sum(
                            entry.response_bytes for entry in client_entries
                        ),
                        "valid_latency_samples_seconds": [
                            entry.latency_seconds
                            for entry in client_entries
                            if entry.valid
                        ],
                    }
                record = {
                    "window": args.window,
                    "bin_start_seconds": bin_start,
                    "bin_end_seconds": bin_end,
                    "scheduled_requests": sum(
                        int(client["scheduled_requests"])
                        for client in clients.values()
                    ),
                    "scheduled_response_bytes": sum(
                        int(client["scheduled_response_bytes"])
                        for client in clients.values()
                    ),
                    "attempts": sum(
                        int(client["attempts"]) for client in clients.values()
                    ),
                    "valid_responses": sum(
                        int(client["valid_responses"])
                        for client in clients.values()
                    ),
                    "response_bytes": sum(
                        int(client["valid_response_bytes"])
                        for client in clients.values()
                    ),
                    "latency_samples_seconds": [entry.latency_seconds for entry in entries],
                    "valid_latency_samples_seconds": [
                        sample
                        for client in clients.values()
                        for sample in client["valid_latency_samples_seconds"]
                    ],
                    "clients": clients,
                }
                output.write(
                    json.dumps(record, separators=(",", ":"), sort_keys=True) + "\n"
                )
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary_path, args.output)
        temporary_path = None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def main() -> int:
    args = _parser().parse_args()
    if not args.window:
        raise SystemExit("--window must not be empty")
    secret = args.secret_file.read_bytes()
    if len(secret) != 32:
        raise SystemExit("secret file must contain exactly 32 bytes")
    try:
        run_id = args.run_id_file.read_text(encoding="ascii")
        slot_count = math.ceil(args.duration_seconds * REQUESTS_PER_SECOND)
        slot_base = _reserve_slots(args.sequence_file, slot_count)
        results = _collect_results(args, secret, run_id, slot_base)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    _write_bins(args, results)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
