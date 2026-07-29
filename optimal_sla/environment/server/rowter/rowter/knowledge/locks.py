"""Per-process locks for mutating one committed knowledge base."""

from __future__ import annotations

import threading
from pathlib import Path

_KB_LOCKS: dict[str, threading.Lock] = {}
_KB_LOCKS_GUARD = threading.Lock()


def kb_mutation_lock(kb_dir: str | Path) -> threading.Lock:
    key = str(Path(kb_dir).resolve())
    with _KB_LOCKS_GUARD:
        lock = _KB_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _KB_LOCKS[key] = lock
        return lock
