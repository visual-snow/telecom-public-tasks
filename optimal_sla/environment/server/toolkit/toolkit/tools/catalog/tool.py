"""CatalogListTool and CatalogReadTool.

Both satisfy the ``Tool`` Protocol (name, description, definition(),
call()) and mirror VectorSearchResult's shape so the existing RagToolCard
frontend can render them unchanged.

Construction validates that ``data_subpath`` points to an existing directory
that contains an INDEX.md file.  A missing or invalid path raises
``ToolConfigError`` at init time (test 7 assertion).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from toolkit.tools.catalog.loader import (
    extract_category_section,
    filter_related_links,
    is_valid_entry_slug,
    list_categories,
    read_entry,
    read_index,
)
from toolkit.tools.catalog.qmd import (
    QmdCatalogBackend,
    normalize_qmd_rows,
)
from toolkit.tools.types import ToolDefinition

# The catalog is English and retrieval is lexical (FTS5 keyword match), so a
# query carrying no Latin search terms — e.g. a message left in Chinese — can
# never match. We detect that and return an actionable error rather than a
# silent empty success the agent would answer ungrounded over.
_ASCII_ALNUM_RE = re.compile(r"[A-Za-z0-9]")


# ---------------------------------------------------------------------------
# Shared result type — mirrors VectorSearchResult so the UI layer is happy.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CatalogResult:
    ok: bool
    chunks: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
    usage: None = None  # no embedder cost


# ---------------------------------------------------------------------------
# Config validation — checks data_subpath at construction time.
# ---------------------------------------------------------------------------


class ToolConfigError(ValueError):
    """Raised when a CatalogTool receives an invalid data_subpath."""


def _resolve_data_dir(data_subpath: str) -> Path:
    """Validate ``data_subpath`` and return its resolved absolute path.

    Resolves to absolute form so the tool isn't sensitive to caller CWD;
    editable-install layouts have burned this project before.
    """
    p = Path(data_subpath).resolve()
    if not p.exists():
        raise ToolConfigError(
            f"catalog data_subpath does not exist: {data_subpath!r}"
        )
    if not p.is_dir():
        raise ToolConfigError(
            f"catalog data_subpath is not a directory: {data_subpath!r}"
        )
    if not (p / "INDEX.md").exists():
        raise ToolConfigError(
            f"catalog data_subpath has no INDEX.md: {data_subpath!r}"
        )
    return p


# ---------------------------------------------------------------------------
# Helper to build a single chunk dict (consistent with VectorSearchResult)
# ---------------------------------------------------------------------------


def _make_chunk(
    text: str,
    slug: str,
    source: str,
    *,
    produces_evidence: bool = True,
) -> dict[str, Any]:
    return {
        "id": f"catalog::{slug}",
        "text_excerpt": text,
        "source": source,
        "heading": None,
        "similarity": 1.0,
        "metadata": {
            "source": source,
            "slug": slug,
            "produces_evidence": produces_evidence,
        },
    }


def _coerce_limit(value: Any, *, default: int, maximum: int) -> int:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        value = default
    return min(value, max(1, maximum))


# ---------------------------------------------------------------------------
# CatalogListTool
# ---------------------------------------------------------------------------

_LIST_DESCRIPTION = (
    "Browse the telecom software catalog. "
    "Navigation, not evidence: list results are not sufficient evidence for recommendations. "
    "With no arguments returns the full index overview. "
    "Pass `category` to drill into a specific category section."
)

_LIST_PARAMETERS = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "category": {
            "type": "string",
            "description": (
                "Optional category slug (e.g. '5g-core'). "
                "Omit to get the full catalog index."
            ),
        },
    },
}


class CatalogListTool:
    """Return the catalog INDEX overview or a single-category section."""

    name: str = "catalog_list"
    description: str = _LIST_DESCRIPTION

    def __init__(self, *, data_subpath: str) -> None:
        self._data_dir = _resolve_data_dir(data_subpath)

    def definition(self, max_results: int = 5) -> ToolDefinition:
        return ToolDefinition(
            name=self.name,
            description=self.description,
            parameters=_LIST_PARAMETERS,
        )

    def call(
        self,
        arguments: dict[str, Any],
        max_results: int,
        max_excerpt_chars: int,
    ) -> CatalogResult:
        category = str(arguments.get("category", "")).strip() or None

        # Re-read INDEX on every call so pipeline regenerations are picked up
        # without restarting the host process. Cost is one ~24KB read per invocation.
        index_text = read_index(self._data_dir)

        if category is None:
            chunk = _make_chunk(
                index_text,
                slug="INDEX",
                source="catalog/INDEX",
                produces_evidence=False,
            )
            return CatalogResult(ok=True, chunks=[chunk])

        section = extract_category_section(index_text, category)
        if section is None:
            known = list_categories(index_text)
            return CatalogResult(
                ok=False,
                error=(
                    f"Unknown category {category!r}. "
                    f"Known categories: {known}"
                ),
            )

        chunk = _make_chunk(
            section,
            slug=category,
            source=f"catalog/{category}",
            produces_evidence=False,
        )
        return CatalogResult(ok=True, chunks=[chunk])


# ---------------------------------------------------------------------------
# CatalogQueryTool
# ---------------------------------------------------------------------------

_QUERY_DESCRIPTION = (
    "Search entry-level telecom catalog pages with full-text retrieval. "
    "The catalog is in English: pass English keywords as `query` (translate "
    "the user's request first if they wrote in another language). "
    "Use returned chunks as evidence for recommendations and comparisons."
)

_QUERY_PARAMETERS = {
    "type": "object",
    "additionalProperties": False,
    "required": ["query"],
    "properties": {
        "query": {
            "type": "string",
            "description": "Natural-language catalog search query.",
        },
        "intent": {
            "type": "string",
            "description": "Optional task intent to steer retrieval.",
        },
        "limit": {
            "type": "number",
            "description": "Optional positive result limit.",
        },
    },
}


class CatalogQueryTool:
    name: str = "catalog_query"
    description: str = _QUERY_DESCRIPTION

    def __init__(
        self,
        *,
        data_subpath: str,
        backend: QmdCatalogBackend | Any,
        default_limit: int = 8,
    ) -> None:
        self._data_dir = _resolve_data_dir(data_subpath)
        self._backend = backend
        self._default_limit = default_limit

    def definition(self, max_results: int = 5) -> ToolDefinition:
        return ToolDefinition(
            name=self.name,
            description=self.description,
            parameters=_QUERY_PARAMETERS,
        )

    def call(
        self,
        arguments: dict[str, Any],
        max_results: int,
        max_excerpt_chars: int,
    ) -> CatalogResult:
        query = str(arguments.get("query", "")).strip()
        if not query:
            return CatalogResult(ok=False, error="query must be a non-empty string")
        intent = str(arguments.get("intent", "")).strip() or None
        limit = _coerce_limit(
            arguments.get("limit"),
            default=self._default_limit,
            maximum=max_results,
        )
        try:
            rows = self._backend.query(query, intent=intent, limit=limit)
            chunks = normalize_qmd_rows(rows, max_excerpt_chars=max_excerpt_chars)
        except Exception as exc:  # noqa: BLE001 — tool boundary: any backend/qmd failure becomes a graceful tool error, never crashes the agent loop.
            return CatalogResult(ok=False, error=str(exc))
        if not chunks:
            if not _ASCII_ALNUM_RE.search(query):
                return CatalogResult(
                    ok=False,
                    error=(
                        "No catalog evidence: the query has no English search "
                        "terms. The catalog is in English — retry `query` with "
                        "English keywords."
                    ),
                )
            if rows:
                return CatalogResult(
                    ok=False,
                    error="catalog returned no entry-level evidence for this query",
                )
        return CatalogResult(ok=True, chunks=chunks)


# ---------------------------------------------------------------------------
# CatalogReadTool
# ---------------------------------------------------------------------------

_READ_DESCRIPTION = (
    "Read a full entry page from the telecom software catalog. "
    "Pass the entry slug (e.g. 'open5gs') to retrieve its wiki page."
)

_READ_PARAMETERS = {
    "type": "object",
    "additionalProperties": False,
    "required": ["slug"],
    "properties": {
        "slug": {
            "type": "string",
            "description": "Entry slug, e.g. 'open5gs'.",
        },
    },
}


class CatalogReadTool:
    """Return a single catalog entry page as a chunk.

    Related-entry links that point to non-existent slugs are stripped from
    the rendered text before returning.
    """

    name: str = "catalog_read"
    description: str = _READ_DESCRIPTION

    def __init__(self, *, data_subpath: str) -> None:
        self._data_dir = _resolve_data_dir(data_subpath)

    def definition(self, max_results: int = 5) -> ToolDefinition:
        return ToolDefinition(
            name=self.name,
            description=self.description,
            parameters=_READ_PARAMETERS,
        )

    def call(
        self,
        arguments: dict[str, Any],
        max_results: int,
        max_excerpt_chars: int,
    ) -> CatalogResult:
        slug = str(arguments.get("slug", "")).strip()
        if not slug:
            return CatalogResult(ok=False, error="slug must be a non-empty string")
        if not is_valid_entry_slug(slug):
            return CatalogResult(
                ok=False,
                error=(
                    f"invalid slug {slug!r}: must be a flat catalog entry id "
                    "(letters, numbers, '_' or '-')"
                ),
            )

        # Re-read the entry on every call so pipeline regenerations are picked
        # up without restarting the host process. Cost is one small file read
        # per invocation.
        text = read_entry(self._data_dir, slug)
        if text is None:
            return CatalogResult(
                ok=False,
                error=f"No catalog entry found for slug {slug!r}",
            )

        text = filter_related_links(text, self._data_dir)
        source = f"catalog/{slug}"
        chunk = _make_chunk(text, slug=slug, source=source)
        return CatalogResult(ok=True, chunks=[chunk])
