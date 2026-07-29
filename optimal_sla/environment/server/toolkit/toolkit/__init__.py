"""Toolkit — pluggable RAG pipeline with smart defaults.

Usage:
    from toolkit import ingest, search

    # Zero config — just works
    ingest("./docs/")
    results = search("your query")

    # Custom backend
    from toolkit.stores import ChromaStore
    store = ChromaStore(path="./my_db")
    ingest("./docs/", store=store)
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from toolkit.pipeline import ingest as _ingest
from toolkit.pipeline import search as _search
from toolkit.plugins import (
    HuggingFaceSource,
    Plugin,
    PluginDownloadError,
    PluginManifest,
    PluginNotFoundError,
    PluginRegistry,
    PluginValidationError,
    Progress,
    ToolEntry,
    load_manifest,
)
from toolkit.types import Chunk, IngestStats, SearchResult

if TYPE_CHECKING:
    from toolkit.types import Embedder, VectorStore


def ingest(
    source: str | Path,
    store: VectorStore | None = None,
    embedder: Embedder | None = None,
    **kwargs,
) -> IngestStats:
    """Ingest files into a vector database.

    With no arguments beyond source, uses ChromaDB locally and
    OpenRouter for embeddings (needs OPENROUTER_API_KEY env var).
    """
    if store is None:
        from toolkit.stores.chroma import ChromaStore

        store = ChromaStore()
    if embedder is None:
        from toolkit.embedders.openrouter import OpenRouterEmbedder

        embedder = OpenRouterEmbedder()
    return _ingest(source, store=store, embedder=embedder, **kwargs)


def search(
    query: str,
    store: VectorStore | None = None,
    embedder: Embedder | None = None,
    n_results: int = 5,
) -> list[SearchResult]:
    """Search the vector database.

    With no store/embedder, uses the same defaults as ingest().
    """
    if store is None:
        from toolkit.stores.chroma import ChromaStore

        store = ChromaStore()
    if embedder is None:
        from toolkit.embedders.openrouter import OpenRouterEmbedder

        embedder = OpenRouterEmbedder()
    return _search(query, store=store, embedder=embedder, n_results=n_results)


__all__ = [
    "ingest",
    "search",
    "IngestStats",
    "SearchResult",
    "Chunk",
    "HuggingFaceSource",
    "Plugin",
    "PluginDownloadError",
    "PluginManifest",
    "PluginNotFoundError",
    "PluginRegistry",
    "PluginValidationError",
    "Progress",
    "ToolEntry",
    "load_manifest",
]
