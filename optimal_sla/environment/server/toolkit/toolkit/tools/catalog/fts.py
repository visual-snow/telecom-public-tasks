"""In-process SQLite FTS5 catalog backend.

A drop-in replacement for ``QmdCatalogBackend.query`` that needs neither the
``qmd`` binary nor a subprocess. On first query it reads every catalog markdown
entry into an in-memory SQLite FTS5 table (one row per entry: slug + title +
body), caches that connection for the process lifetime, and answers queries with
``... WHERE catalog MATCH ? ORDER BY bm25(catalog) LIMIT ?`` — sub-millisecond.

Rows are shaped to match what ``normalize_qmd_rows`` consumes (``file`` ->
slug, ``snippet`` -> excerpt, ``title``, ``score``, ``docid``), so the existing
``CatalogQueryTool`` works unchanged.

Stdlib ``sqlite3`` only; no third-party deps.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from toolkit.tools.catalog import metrics

_INDEX_STEM = "INDEX"
# A row's bm25() score is a non-negative "distance" (lower = better). We expose
# it via a 1/(1+score) transform so larger == more relevant, matching the
# similarity orientation normalize_qmd_rows expects from a qmd score.
_TITLE_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)
# FTS5 query syntax is unforgiving with bare punctuation; we tokenize the
# user's text into bare words and OR them so arbitrary natural-language input
# never raises sqlite3.OperationalError. The catalog is English, so matching on
# Latin/digit runs is deliberate: it salvages the embedded English a non-Latin
# query carries (e.g. "推荐一个开源的5G核心网" -> "5G"), which a Unicode \w+
# tokenizer would instead glue to the surrounding CJK into one unmatchable
# token. A query with NO Latin terms tokenizes to nothing here and is turned
# into an actionable "use English keywords" error at the tool layer.
_WORD_RE = re.compile(r"[A-Za-z0-9]+")


class FtsCatalogError(RuntimeError):
    """Raised when the FTS5 backend cannot build or query its index."""


class FtsCatalogBackend:
    def __init__(self, *, data_dir: Path, collection: str) -> None:
        self.data_dir = Path(data_dir).resolve()
        self.collection = collection
        self._conn: sqlite3.Connection | None = None
        # One shared :memory: connection is reused for the process lifetime, but
        # the agent runs queries on a thread pool (anyio.to_thread). A single
        # sqlite3 connection is NOT safe for concurrent use across threads: two
        # threads issuing execute()/fetchall() on the same connection interleave
        # at the C level and corrupt each other's result sets (observed under the
        # load test as empty rows and wrong-arity tuples). Serialize every build
        # and query through this lock — FTS5 reads are sub-millisecond, so the
        # lock is not a throughput bottleneck. The build guard also makes
        # _ensure_index idempotent under a concurrent first-query stampede, so the
        # index is built exactly once.
        self._lock = threading.Lock()
        self.build_count = 0

    @property
    def context_text(self) -> str:
        return (
            "Curated open-source telecom software catalog. "
            "Each page is one tool entry."
        )

    def query(self, query: str, *, intent: str | None, limit: int) -> list[dict[str, Any]]:
        # Time the whole call (index build on the first query is part of the
        # observed latency the load test cares about). perf_counter is monotonic.
        started = time.perf_counter()
        query_key = _normalized_query_key(query, intent)
        try:
            return self._query(query, intent=intent, limit=limit)
        finally:
            metrics.record_query(query_key, time.perf_counter() - started)

    def _query(self, query: str, *, intent: str | None, limit: int) -> list[dict[str, Any]]:
        match_expr = _to_match_expression(query, intent)
        if not match_expr:
            return []
        # Hold the lock across build-or-reuse AND execute+fetch so the connection
        # is never touched by two threads at once. The fetch must complete inside
        # the lock — a cursor left open while another thread executes on the same
        # connection is exactly the corruption this guards against.
        with self._lock:
            conn = self._ensure_index()
            try:
                cursor = conn.execute(
                    "SELECT slug, title, body, bm25(catalog) AS score "
                    "FROM catalog WHERE catalog MATCH ? "
                    "ORDER BY bm25(catalog) LIMIT ?",
                    (match_expr, max(1, limit)),
                )
                fetched = cursor.fetchall()
            except sqlite3.OperationalError as exc:
                raise FtsCatalogError(f"catalog FTS5 query failed: {exc}") from exc
        return [self._row(rank, row) for rank, row in enumerate(fetched, start=1)]

    def _row(self, rank: int, row: sqlite3.Row) -> dict[str, Any]:
        slug = row["slug"]
        return {
            "docid": f"#{rank}",
            "score": _bm25_to_similarity(row["score"]),
            "file": f"qmd://{self.collection}/{slug}.md",
            "title": row["title"] or slug,
            "snippet": row["body"],
        }

    def _ensure_index(self) -> sqlite3.Connection:
        if self._conn is not None:
            return self._conn
        conn = sqlite3.connect(":memory:", check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute(
                "CREATE VIRTUAL TABLE catalog USING fts5("
                "slug UNINDEXED, title, body, tokenize='porter unicode61')"
            )
        except sqlite3.OperationalError as exc:
            conn.close()
            raise FtsCatalogError(
                f"SQLite build lacks FTS5 support: {exc}"
            ) from exc
        rows = list(self._iter_entries())
        conn.executemany(
            "INSERT INTO catalog (slug, title, body) VALUES (?, ?, ?)", rows
        )
        conn.commit()
        self._conn = conn
        self.build_count += 1
        metrics.record_index_build()
        return conn

    def _iter_entries(self) -> list[tuple[str, str, str]]:
        entries: list[tuple[str, str, str]] = []
        for path in sorted(self.data_dir.rglob("*.md")):
            if not path.is_file():
                continue
            slug = path.stem
            # INDEX.md is navigation, not an entry; never index it as evidence.
            if slug.upper() == _INDEX_STEM:
                continue
            body = path.read_text(encoding="utf-8")
            entries.append((slug, _title_from_body(body), body))
        return entries


def _title_from_body(body: str) -> str:
    match = _TITLE_RE.search(body)
    if match is None:
        return ""
    return match.group(1).strip()


def _to_match_expression(query: str, intent: str | None) -> str:
    words = _WORD_RE.findall(query)
    if intent:
        words.extend(_WORD_RE.findall(intent))
    if not words:
        return ""
    # Quote each token so reserved FTS5 words (e.g. "OR", "NEAR") are treated as
    # literals, then OR them for recall over the curated catalog.
    return " OR ".join(f'"{word}"' for word in words)


def _normalized_query_key(query: str, intent: str | None) -> str:
    parts = [word.lower() for word in _WORD_RE.findall(query)]
    if intent:
        parts.extend(word.lower() for word in _WORD_RE.findall(intent))
    normalized = "\0".join(parts)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _bm25_to_similarity(score: float | None) -> float:
    if score is None:
        return 0.0
    # bm25() returns a non-negative distance (0 best). Map to (0, 1].
    return 1.0 / (1.0 + abs(float(score)))
