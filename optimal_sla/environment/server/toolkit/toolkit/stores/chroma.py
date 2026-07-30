"""ChromaDB vector store backend."""

from __future__ import annotations

import threading

from toolkit.stores.errors import VectorStoreOpenError
from toolkit.types import SearchResult

# chromadb's PersistentClient mutates a process-global SharedSystemClient, so two
# threads constructing clients at once corrupt it (KeyError / "'RustBindingsAPI'
# object has no attribute 'bindings'"). Serialize every open process-wide so a
# concurrent burst cannot race the shared client. Opens are fast and the caller
# caches stores, so this lock is not a throughput bottleneck.
_CHROMA_OPEN_LOCK = threading.Lock()


class ChromaStore:
    """Store and search vectors in ChromaDB."""

    def __init__(
        self,
        path: str = "./chroma_db",
        collection_name: str = "documents",
        create: bool = True,
    ):
        import chromadb
        from chromadb.config import Settings
        from chromadb.errors import NotFoundError
        from pathlib import Path as _Path

        self.path = path
        self.collection_name = collection_name

        if not create and not _Path(path).is_dir():
            raise VectorStoreOpenError(f"Vector store path not found: {path}")

        with _CHROMA_OPEN_LOCK:
            try:
                self._client = chromadb.PersistentClient(
                    path=path,
                    settings=Settings(anonymized_telemetry=False),
                )
            except (KeyError, AttributeError) as exc:
                raise VectorStoreOpenError(
                    f"Failed to open vector store at {path}: {exc}"
                ) from exc

            if create:
                self._collection = self._client.get_or_create_collection(
                    name=collection_name,
                    metadata={"hnsw:space": "cosine"},
                )
                return

            try:
                self._collection = self._client.get_collection(name=collection_name)
            except NotFoundError as exc:
                raise VectorStoreOpenError(
                    f'Collection "{collection_name}" not found at {path}'
                ) from exc

    def add(
        self,
        ids: list[str],
        embeddings: list[list[float]],
        documents: list[str],
        metadatas: list[dict],
    ) -> None:
        """Add documents with their embeddings to the collection."""
        self._collection.add(
            ids=ids,
            embeddings=embeddings,
            documents=documents,
            metadatas=metadatas,
        )

    def search(
        self, embedding: list[float], n_results: int = 5
    ) -> list[SearchResult]:
        """Find nearest neighbors for an embedding vector."""
        results = self._collection.query(
            query_embeddings=[embedding],
            n_results=n_results,
            include=["documents", "metadatas", "distances"],
        )
        return [
            SearchResult(text=doc, distance=dist, metadata=meta, doc_id=doc_id)
            for doc_id, doc, meta, dist in zip(
                results["ids"][0],
                results["documents"][0],
                results["metadatas"][0],
                results["distances"][0],
            )
        ]

    def get(
        self, where: dict | None = None, limit: int | None = None
    ) -> list[SearchResult]:
        """Enumerate chunks (optionally filtered/limited) without a query vector.

        `.get()` has no distances, so each result carries a neutral 0.0.
        """
        results = self._collection.get(
            where=where,
            limit=limit,
            include=["documents", "metadatas"],
        )
        return [
            SearchResult(text=doc, distance=0.0, metadata=meta, doc_id=doc_id)
            for doc_id, doc, meta in zip(
                results["ids"],
                results["documents"],
                results["metadatas"],
            )
        ]

    def delete(self, where: dict) -> None:
        """Delete all chunks matching a metadata filter."""
        self._collection.delete(where=where)

    def upsert(
        self,
        ids: list[str],
        embeddings: list[list[float]],
        documents: list[str],
        metadatas: list[dict],
    ) -> None:
        """Insert or replace chunks by ID."""
        self._collection.upsert(
            ids=ids,
            embeddings=embeddings,
            documents=documents,
            metadatas=metadatas,
        )

    def count(self) -> int:
        """Return the number of documents in the collection."""
        return self._collection.count()

    def list_collections(self) -> list[str]:
        """Return every collection name in this Chroma client's database."""
        return [c.name for c in self._client.list_collections()]
