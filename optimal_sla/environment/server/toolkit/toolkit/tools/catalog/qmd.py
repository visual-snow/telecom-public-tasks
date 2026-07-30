from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

Runner = Callable[..., subprocess.CompletedProcess[str]]
VersionProvider = Callable[[], str]

_META_FILE = ".catalog-query-indexed.json"
_CONTEXT_TEXT = "Curated open-source telecom software catalog. Each page is one tool entry."
_VERSION_RE = re.compile(r"\b(\d+\.\d+\.\d+)\b")
QMD_QUERY_TIMEOUT_S = 60
QMD_BUILD_TIMEOUT_S = 300


class QmdCommandError(RuntimeError):
    pass


@dataclass(frozen=True)
class CatalogFingerprint:
    latest_markdown_mtime_ns: int
    markdown_file_count: int


def _default_runner(
    args: list[str],
    env: Mapping[str, str],
    *,
    timeout: int = QMD_QUERY_TIMEOUT_S,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        env={**os.environ, **dict(env)},
        text=True,
        capture_output=True,
        check=False,
        timeout=timeout,
    )


def _default_version_provider() -> str:
    try:
        result = _default_runner(
            ["qmd", "--version"], {}, timeout=QMD_QUERY_TIMEOUT_S
        )
    except subprocess.TimeoutExpired as exc:
        raise QmdCommandError("qmd --version timed out") from exc
    if result.returncode != 0:
        stderr = result.stderr.strip() or result.stdout.strip()
        raise QmdCommandError(stderr or "qmd --version failed")
    return parse_qmd_version(result.stdout.strip() or result.stderr.strip())


def parse_qmd_version(output: str) -> str:
    match = _VERSION_RE.search(output)
    if match is None:
        raise QmdCommandError(f"could not parse qmd version from: {output!r}")
    return match.group(1)


def catalog_fingerprint(data_dir: Path) -> CatalogFingerprint:
    files = [path for path in data_dir.rglob("*.md") if path.is_file()]
    latest = max((path.stat().st_mtime_ns for path in files), default=0)
    return CatalogFingerprint(
        latest_markdown_mtime_ns=latest,
        markdown_file_count=len(files),
    )


class QmdCatalogBackend:
    def __init__(
        self,
        *,
        data_dir: Path,
        index_dir: Path,
        index_name: str,
        collection: str,
        runner: Runner = _default_runner,
        qmd_version_provider: VersionProvider = _default_version_provider,
    ) -> None:
        self.data_dir = data_dir.resolve()
        self.index_dir = index_dir.resolve()
        self.index_name = index_name
        self.collection = collection
        self._runner = runner
        self._qmd_version_provider = qmd_version_provider

    @property
    def context_text(self) -> str:
        return _CONTEXT_TEXT

    def ensure_index(self) -> None:
        self.index_dir.mkdir(parents=True, exist_ok=True)
        qmd_version = self._qmd_version()
        fingerprint = catalog_fingerprint(self.data_dir)
        if not self._index_path.exists() or not self._metadata_path.exists():
            self._rebuild(qmd_version, fingerprint)
            return
        metadata = self._read_metadata()
        if metadata is None or not self._structural_metadata_matches(metadata, qmd_version):
            self._rebuild(qmd_version, fingerprint)
            return
        if not self._fingerprint_metadata_matches(metadata, fingerprint):
            self._run(["update"], timeout=QMD_BUILD_TIMEOUT_S)
            self._run(["embed"], timeout=QMD_BUILD_TIMEOUT_S)
            self._write_metadata(qmd_version, fingerprint)

    def _rebuild(self, qmd_version: str, fingerprint: CatalogFingerprint) -> None:
        if self.index_dir.exists():
            shutil.rmtree(self.index_dir)
        self.index_dir.mkdir(parents=True, exist_ok=True)
        self._run(
            ["collection", "add", str(self.data_dir), "--name", self.collection],
            timeout=QMD_BUILD_TIMEOUT_S,
        )
        self._run(
            ["context", "add", f"qmd://{self.collection}/", _CONTEXT_TEXT],
            timeout=QMD_BUILD_TIMEOUT_S,
        )
        self._run(["embed"], timeout=QMD_BUILD_TIMEOUT_S)
        self._write_metadata(qmd_version, fingerprint)

    def query(self, query: str, *, intent: str | None, limit: int) -> list[dict[str, Any]]:
        self.ensure_index()
        query_text = _single_line(query)
        query_doc = query_text
        intent_text = _single_line(intent or "")
        if intent_text:
            query_doc = f"intent: {intent_text}\nlex: {query_text}\nvec: {query_text}"
        # --no-rerank skips qmd's CPU LLM reranker (~37s/query on this catalog) and
        # orders by RRF scores instead. For ~170 curated entries the speedup (45s -> 3s)
        # far outweighs the marginal ranking gain.
        result = self._run(
            [
                "query",
                query_doc,
                "--json",
                "-n",
                str(limit),
                "-c",
                self.collection,
                "--no-rerank",
            ],
            timeout=QMD_QUERY_TIMEOUT_S,
        )
        try:
            parsed = json.loads(result.stdout or "[]")
        except json.JSONDecodeError as exc:
            raise QmdCommandError(f"qmd returned invalid JSON: {exc}") from exc
        if not isinstance(parsed, list):
            raise QmdCommandError("qmd returned JSON that is not a list")
        return [row for row in parsed if isinstance(row, dict)]

    @property
    def _index_path(self) -> Path:
        return self.index_dir / "index.sqlite"

    @property
    def _metadata_path(self) -> Path:
        return self.index_dir / _META_FILE

    def _env(self) -> dict[str, str]:
        return {
            "INDEX_PATH": str(self._index_path),
            "QMD_CONFIG_DIR": str(self.index_dir / "config"),
        }

    def _run(self, args: list[str], *, timeout: int) -> subprocess.CompletedProcess[str]:
        full_args = ["qmd", "--index", self.index_name, *args]
        try:
            result = self._runner(full_args, self._env(), timeout=timeout)
        except FileNotFoundError as exc:
            raise QmdCommandError("qmd is not installed; catalog_query cannot run") from exc
        except subprocess.TimeoutExpired as exc:
            raise QmdCommandError(
                f"qmd command timed out after {timeout}s ({' '.join(full_args)})"
            ) from exc
        if result.returncode != 0:
            stderr = result.stderr.strip() or result.stdout.strip()
            raise QmdCommandError(f"qmd command failed ({' '.join(full_args)}): {stderr}")
        return result

    def _qmd_version(self) -> str:
        try:
            return self._qmd_version_provider()
        except FileNotFoundError as exc:
            raise QmdCommandError("qmd is not installed; catalog_query cannot run") from exc

    def _read_metadata(self) -> dict[str, Any] | None:
        try:
            metadata = json.loads(self._metadata_path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return None
        if not isinstance(metadata, dict):
            return None
        return metadata

    def _structural_metadata_matches(self, metadata: Mapping[str, Any], qmd_version: str) -> bool:
        return (
            metadata.get("qmd_version") == qmd_version
            and metadata.get("collection") == self.collection
            and metadata.get("data_dir") == str(self.data_dir)
        )

    def _fingerprint_metadata_matches(
        self, metadata: Mapping[str, Any], fingerprint: CatalogFingerprint
    ) -> bool:
        return (
            metadata.get("latest_markdown_mtime_ns") == fingerprint.latest_markdown_mtime_ns
            and metadata.get("markdown_file_count") == fingerprint.markdown_file_count
        )

    def _metadata(self, qmd_version: str, fingerprint: CatalogFingerprint) -> dict[str, Any]:
        return {
            "qmd_version": qmd_version,
            "collection": self.collection,
            "data_dir": str(self.data_dir),
            "latest_markdown_mtime_ns": fingerprint.latest_markdown_mtime_ns,
            "markdown_file_count": fingerprint.markdown_file_count,
        }

    def _write_metadata(self, qmd_version: str, fingerprint: CatalogFingerprint) -> None:
        self._metadata_path.write_text(
            json.dumps(self._metadata(qmd_version, fingerprint), indent=2, sort_keys=True),
            encoding="utf-8",
        )


def _single_line(text: str) -> str:
    return " ".join(text.split())


def normalize_qmd_rows(rows: list[dict[str, Any]], *, max_excerpt_chars: int) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    for rank, row in enumerate(rows, start=1):
        slug = _slug_from_file(str(row.get("file", "")))
        # qmd lowercases on-disk names, so INDEX.md comes back as index.md; drop
        # any casing so the navigation index never becomes citable evidence.
        if not slug or slug.upper() == "INDEX":
            continue
        text = _bounded_excerpt(str(row.get("snippet") or row.get("body") or ""), max_excerpt_chars)
        if not text:
            continue
        docid = str(row.get("docid") or f"rank-{rank}")
        source = f"catalog/{slug}"
        chunks.append({
            "id": f"catalog::{slug}::qmd::{docid}",
            "text_excerpt": text,
            "source": source,
            "heading": _heading_from_text(text),
            "similarity": _normalized_score(row.get("score"), rank),
            "metadata": {
                "source": source,
                "slug": slug,
                "tool_name": row.get("title") or slug,
                "retrieval_backend": "qmd",
                "qmd_docid": row.get("docid"),
                "produces_evidence": True,
            },
        })
    return chunks


def _slug_from_file(file_ref: str) -> str:
    name = file_ref.rstrip("/").rsplit("/", 1)[-1]
    if name.endswith(".md"):
        return name[:-3]
    return name


def _bounded_excerpt(text: str, max_excerpt_chars: int) -> str:
    text = text.strip()
    if max_excerpt_chars <= 0:
        return ""
    return text[:max_excerpt_chars].strip()


def _heading_from_text(text: str) -> str | None:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            return stripped.lstrip("#").strip() or None
    return None


def _normalized_score(score: Any, rank: int) -> float:
    try:
        value = float(score)
    except (TypeError, ValueError):
        return 1.0 / max(1, rank)
    if not math.isfinite(value):
        return 1.0 / max(1, rank)
    return max(0.0, min(1.0, value))
