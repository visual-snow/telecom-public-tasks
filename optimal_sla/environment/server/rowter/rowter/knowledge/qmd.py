"""Small adapter around the optional QMD CLI.

All QMD command syntax lives here so runtime code can depend on ``QmdRunner``
without knowing which subcommands and flags the installed CLI expects.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_INDEX_NAME = "rowter"
QMD_SEARCH_TIMEOUT_S = 60
QMD_BUILD_TIMEOUT_S = 300


@dataclass(frozen=True)
class QmdHit:
    doc_id: str
    text: str
    source: str
    score: float
    metadata: dict[str, Any]


class QmdRunner:
    def build(self, *, content_dir: Path, index_dir: Path) -> None:
        # Rebuild from scratch: the QMD index is a derived artifact, and
        # `qmd collection add` is not idempotent (it errors if the collection
        # already exists), so re-commit and repair must start from a clean index.
        shutil.rmtree(index_dir, ignore_errors=True)
        index_dir.mkdir(parents=True, exist_ok=True)
        env = _env(index_dir)
        subprocess.run(
            [
                "qmd",
                "--index",
                _INDEX_NAME,
                "collection",
                "add",
                str(content_dir),
            ],
            check=True,
            capture_output=True,
            env=env,
            text=True,
            timeout=QMD_BUILD_TIMEOUT_S,
        )
        subprocess.run(
            ["qmd", "--index", _INDEX_NAME, "update"],
            check=True,
            capture_output=True,
            env=env,
            text=True,
            timeout=QMD_BUILD_TIMEOUT_S,
        )

    def search(self, *, index_dir: Path, query: str, limit: int) -> tuple[QmdHit, ...]:
        index_dir.mkdir(parents=True, exist_ok=True)
        completed = subprocess.run(
            [
                "qmd",
                "--index",
                _INDEX_NAME,
                "search",
                query,
                "--json",
                "-n",
                str(limit),
            ],
            check=True,
            capture_output=True,
            env=_env(index_dir),
            text=True,
            timeout=QMD_SEARCH_TIMEOUT_S,
        )
        return tuple(_hit_from_raw(hit) for hit in _extract_hits(completed.stdout))


def _env(index_dir: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["QMD_CONFIG_DIR"] = str(index_dir / "config")
    env["INDEX_PATH"] = str(index_dir / "index.sqlite")
    return env


def _extract_hits(stdout: str) -> list[dict[str, Any]]:
    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise ValueError("Invalid QMD JSON output") from exc

    if isinstance(payload, list):
        raw_hits = payload
    elif isinstance(payload, dict):
        raw_hits = payload.get("results", payload.get("hits"))
    else:
        raw_hits = None

    if not isinstance(raw_hits, list):
        raise ValueError("QMD JSON output must be a list or contain results/hits")

    hits: list[dict[str, Any]] = []
    for raw_hit in raw_hits:
        if not isinstance(raw_hit, dict):
            raise ValueError("QMD JSON hit must be an object")
        hits.append(raw_hit)
    return hits


def _hit_from_raw(raw: dict[str, Any]) -> QmdHit:
    text = _required_string(raw, ("text", "snippet", "content"), field_name="text")
    source = _required_string(raw, ("source", "path", "file"), field_name="source")
    doc_id = _first_string(
        raw, ("docid", "id", "doc_id", "path", "source"), default=source
    )
    score = _score(raw)

    metadata = raw.get("metadata")
    if isinstance(metadata, dict):
        metadata = dict(metadata)
    else:
        metadata = {
            key: value
            for key, value in raw.items()
            if key
            not in {
                "id",
                "docid",
                "doc_id",
                "path",
                "source",
                "text",
                "snippet",
                "content",
                "file",
                "score",
                "similarity",
                "metadata",
            }
        }

    return QmdHit(
        doc_id=doc_id,
        text=text,
        source=source,
        score=score,
        metadata=metadata,
    )


def _first_string(
    raw: dict[str, Any], keys: tuple[str, ...], *, default: str | None = None
) -> str:
    for key in keys:
        value = raw.get(key)
        if value is not None:
            return str(value)
    if default is not None:
        return default
    return ""


def _required_string(
    raw: dict[str, Any], keys: tuple[str, ...], *, field_name: str
) -> str:
    value = _first_string(raw, keys)
    if value == "":
        raise ValueError(f"QMD JSON hit missing {field_name}")
    return value


def _score(raw: dict[str, Any]) -> float:
    value = raw.get("score", raw.get("similarity"))
    if value is None:
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        raise ValueError("QMD JSON hit has invalid score") from None
