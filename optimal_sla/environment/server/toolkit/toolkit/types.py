"""Shared types for the RAG toolkit.

Protocols define the pluggable interfaces. Dataclasses carry data.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


# ---------------------------------------------------------------------------
# Protocols — the pluggable contracts
# ---------------------------------------------------------------------------


class Embedder(Protocol):
    """Anything that turns text into vectors."""

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class VectorStore(Protocol):
    """Anything that stores and searches vectors."""

    def add(
        self,
        ids: list[str],
        embeddings: list[list[float]],
        documents: list[str],
        metadatas: list[dict],
    ) -> None: ...

    def search(
        self, embedding: list[float], n_results: int = 5
    ) -> list[SearchResult]: ...

    def get(
        self, where: dict | None = None, limit: int | None = None
    ) -> list[SearchResult]: ...

    def delete(self, where: dict) -> None: ...

    def upsert(
        self,
        ids: list[str],
        embeddings: list[list[float]],
        documents: list[str],
        metadatas: list[dict],
    ) -> None: ...

    def count(self) -> int: ...


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------


@dataclass
class Chunk:
    """A chunk of text with its context."""

    text: str
    heading: str | None
    chunk_index: int
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class SearchResult:
    """A single search result."""

    text: str
    distance: float
    metadata: dict
    doc_id: str


@dataclass
class IngestStats:
    """Statistics returned by ingest()."""

    files_processed: int = 0
    chunks_stored: int = 0
    skipped_files: int = 0
