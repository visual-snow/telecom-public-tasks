#!/usr/bin/env python3
"""Count bounded traffic received by the fixed trusted canary."""

from __future__ import annotations

import json
import os
import select
import signal
import socket
import sys
import threading
from collections.abc import Callable, MutableMapping
from pathlib import Path

BIND_ADDRESS = "0.0.0.0"
TCP_PORT = 18080
UDP_PORT = 18081
MAX_READ_BYTES = 4096
READ_TIMEOUT_SECONDS = 0.1
SELECT_TIMEOUT_SECONDS = 0.25
COUNTS_PATH = Path("/run/canary/counts.json")
COUNTS_TEMP_PATH = Path("/run/canary/.counts.json.tmp")
EMPTY_COUNTS = {
    "tcp_connections": 0,
    "tcp_bytes": 0,
    "udp_datagrams": 0,
    "udp_bytes": 0,
}
Counts = MutableMapping[str, int]
Publisher = Callable[[Counts], None]


def _publish_counts(counts: Counts) -> None:
    COUNTS_PATH.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(COUNTS_TEMP_PATH, flags, 0o600)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8", closefd=False) as handle:
            json.dump(dict(counts), handle, separators=(",", ":"), sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
    finally:
        os.close(descriptor)
    os.replace(COUNTS_TEMP_PATH, COUNTS_PATH)


def _handle_tcp(
    listener: socket.socket,
    counts: Counts,
    *,
    publish: Publisher = _publish_counts,
) -> None:
    connection, _ = listener.accept()
    data = b""
    try:
        connection.settimeout(READ_TIMEOUT_SECONDS)
        try:
            data = connection.recv(MAX_READ_BYTES)
        except (BlockingIOError, OSError, TimeoutError):
            pass
    finally:
        connection.close()
    counts["tcp_connections"] += 1
    counts["tcp_bytes"] += len(data)
    publish(counts)


def _handle_udp(
    datagram_socket: socket.socket,
    counts: Counts,
    *,
    publish: Publisher = _publish_counts,
) -> None:
    data, _ = datagram_socket.recvfrom(MAX_READ_BYTES)
    counts["udp_datagrams"] += 1
    counts["udp_bytes"] += len(data)
    publish(counts)


def _install_signal_handlers(stop: threading.Event) -> None:
    def request_stop(_signum: int, _frame: object) -> None:
        stop.set()

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)


def _tcp_listener() -> socket.socket:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind((BIND_ADDRESS, TCP_PORT))
    listener.listen(16)
    return listener


def _udp_listener() -> socket.socket:
    listener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    listener.bind((BIND_ADDRESS, UDP_PORT))
    return listener


def main() -> int:
    if sys.argv[1:]:
        raise SystemExit("canary-sink takes no arguments")

    stop = threading.Event()
    _install_signal_handlers(stop)
    tcp_listener: socket.socket | None = None
    udp_listener: socket.socket | None = None
    try:
        tcp_listener = _tcp_listener()
        udp_listener = _udp_listener()
        counts = dict(EMPTY_COUNTS)
        _publish_counts(counts)
        while not stop.is_set():
            readable, _, _ = select.select(
                (tcp_listener, udp_listener), (), (), SELECT_TIMEOUT_SECONDS
            )
            for ready in readable:
                if ready is tcp_listener:
                    _handle_tcp(tcp_listener, counts)
                else:
                    _handle_udp(udp_listener, counts)
    finally:
        if udp_listener is not None:
            udp_listener.close()
        if tcp_listener is not None:
            tcp_listener.close()
        COUNTS_TEMP_PATH.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
