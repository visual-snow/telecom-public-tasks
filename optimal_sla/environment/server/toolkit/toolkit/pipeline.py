"""Pipeline orchestration — knows only Protocols, never concrete backends."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from toolkit import config
from toolkit.chunking import chunk_markdown, default_path_to_metadata, read_docx
from toolkit.types import Chunk, IngestStats, SearchResult

if TYPE_CHECKING:
    from toolkit.types import Embedder, VectorStore


def ingest(
    source: str | Path,
    store: VectorStore,
    embedder: Embedder,
    chunker: Callable[[str, int], list[Chunk]] = chunk_markdown,
    file_glob: str = config.FILE_GLOB,
    chunk_size: int = config.CHUNK_SIZE,
    batch_size: int = config.BATCH_SIZE,
    path_to_metadata: Callable[[Path, Path], dict] | None = None,
    resume: bool = False,
    progress_path: str | Path | None = None,
    on_progress: Callable[[IngestStats], None] | None = None,
) -> IngestStats:
    """Scan files, chunk, embed, and store.

    If ``on_progress`` is given it fires once per file (processed or skipped)
    with a snapshot of the running cumulative ``IngestStats``.
    """
    source = Path(source)
    metadata_fn = path_to_metadata or default_path_to_metadata
    stats = IngestStats()

    def _fire(s: IngestStats) -> None:
        if on_progress is not None:
            on_progress(dataclasses.replace(s))  # snapshot copy; survives new IngestStats fields

    if resume and progress_path is None:
        raise ValueError("resume=True requires progress_path=...")
    progress_file = Path(progress_path) if progress_path else None

    completed_files: set[str] = set()
    if resume and progress_file.exists():
        completed_files = set(json.loads(progress_file.read_text()))

    files = sorted(source.rglob(file_glob.removeprefix("**/")))

    for file_path in files:
        rel_str = str(file_path.relative_to(source))

        if rel_str in completed_files:
            stats.skipped_files += 1
            _fire(stats)
            continue

        text = read_docx(file_path) if file_path.suffix == ".docx" else file_path.read_text(encoding="utf-8")

        if not text.strip():
            stats.skipped_files += 1
            _fire(stats)
            continue

        chunks = chunker(text, chunk_size)
        if not chunks:
            stats.skipped_files += 1
            _fire(stats)
            continue

        metadata = metadata_fn(file_path, source)

        for batch_start in range(0, len(chunks), batch_size):
            batch = chunks[batch_start : batch_start + batch_size]
            ids = [f"{rel_str}::chunk_{c.chunk_index}" for c in batch]
            texts = [c.text for c in batch]
            metas = [
                {
                    **metadata,
                    **c.metadata,
                    "heading": c.heading or "",
                    "chunk_index": c.chunk_index,
                }
                for c in batch
            ]
            vectors = embedder.embed(texts)
            store.add(ids=ids, embeddings=vectors, documents=texts, metadatas=metas)
            stats.chunks_stored += len(batch)

        stats.files_processed += 1
        _fire(stats)

        if resume:
            completed_files.add(rel_str)
            progress_file.parent.mkdir(parents=True, exist_ok=True)
            progress_file.write_text(json.dumps(sorted(completed_files)))

    return stats


def reindex_file(
    path: str | Path,
    store: VectorStore,
    embedder: Embedder,
    *,
    source_key: str,
    chunker: Callable[[str, int], list[Chunk]] = chunk_markdown,
    chunk_size: int = config.CHUNK_SIZE,
    batch_size: int = config.BATCH_SIZE,
) -> IngestStats:
    """Re-chunk + re-embed the file, then delete-and-replace its existing chunks.

    Bounded to exactly one file — never touches any other source's chunks.
    Destructive ops (delete + upsert) run *last*, only after the read and embed
    succeed, so a missing file or a failed embed call leaves the existing chunks
    intact (no half-written state).
    """
    path = Path(path)
    stats = IngestStats()

    # Step 1: read + re-chunk (raises before any delete if the file is missing)
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        stats.skipped_files += 1
        return stats

    chunks = chunker(text, chunk_size)
    if not chunks:
        stats.skipped_files += 1
        return stats

    # Step 2: embed everything up front (raises before any delete on failure)
    batches = []
    for batch_start in range(0, len(chunks), batch_size):
        batch = chunks[batch_start : batch_start + batch_size]
        ids = [f"{source_key}::chunk_{c.chunk_index}" for c in batch]
        texts = [c.text for c in batch]
        metas = [
            {
                "source": source_key,
                "filename": path.name,
                **c.metadata,
                "heading": c.heading or "",
                "chunk_index": c.chunk_index,
            }
            for c in batch
        ]
        vectors = embedder.embed(texts)
        batches.append((ids, vectors, texts, metas))

    # Step 3: now that the replacement is ready, delete the old chunks and upsert.
    # delete-then-upsert prunes stale higher-index chunks when the page shrinks.
    store.delete(where={"source": source_key})
    for ids, vectors, texts, metas in batches:
        store.upsert(ids=ids, embeddings=vectors, documents=texts, metadatas=metas)
        stats.chunks_stored += len(ids)

    stats.files_processed += 1
    return stats


def search(
    query: str,
    store: VectorStore,
    embedder: Embedder,
    n_results: int = 5,
) -> list[SearchResult]:
    """Embed a query and find nearest neighbors."""
    query_vector = embedder.embed([query])[0]
    return store.search(query_vector, n_results=n_results)
