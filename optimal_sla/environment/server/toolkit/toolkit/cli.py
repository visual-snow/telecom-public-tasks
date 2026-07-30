"""CLI for toolkit.

Usage:
    toolkit ingest ./docs/
    toolkit search "query"
    toolkit info

All defaults live in `toolkit/config.py` — touch them there, not here.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from toolkit import config


def main(argv: list[str] | None = None) -> None:
    from dotenv import load_dotenv

    load_dotenv()

    parser = _build_parser()
    args = parser.parse_args(argv)

    commands = {
        "ingest": _run_ingest,
        "search": _run_search,
        "info": _run_info,
    }
    handler = commands.get(args.command)
    if handler is None:
        parser.print_help()
        sys.exit(1)
    handler(args)


def _add_db_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--db-path", default=config.DEFAULT_DB_PATH, help="Database path")
    p.add_argument("--collection", default=config.DEFAULT_COLLECTION, help="Collection name")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="toolkit",
        description="Build and search vector databases from markdown files.",
    )
    sub = parser.add_subparsers(dest="command")

    p_ingest = sub.add_parser("ingest", help="Ingest files into a vector database")
    p_ingest.add_argument("directory", help="Directory containing files")
    _add_db_args(p_ingest)
    p_ingest.add_argument("--chunk-size", type=int, default=config.CHUNK_SIZE, help="Max chars per chunk")
    p_ingest.add_argument("--batch-size", type=int, default=config.BATCH_SIZE, help="Embedding batch size")
    p_ingest.add_argument("--model", default=config.DEFAULT_EMBEDDING_MODEL, help="Embedding model")
    p_ingest.add_argument("--glob", default=config.FILE_GLOB, help="File glob pattern")
    p_ingest.add_argument("--resume", action="store_true", help="Skip already-ingested files")

    p_search = sub.add_parser("search", help="Search the vector database")
    p_search.add_argument("query", help="Search query text")
    _add_db_args(p_search)
    p_search.add_argument("--model", default=config.DEFAULT_EMBEDDING_MODEL, help="Embedding model")
    p_search.add_argument("-n", "--n-results", type=int, default=5, help="Number of results")

    p_info = sub.add_parser("info", help="Show database statistics")
    _add_db_args(p_info)

    return parser


def _run_ingest(args) -> None:
    from toolkit.embedders.openrouter import OpenRouterEmbedder
    from toolkit.pipeline import ingest
    from toolkit.stores.chroma import ChromaStore

    store = ChromaStore(path=args.db_path, collection_name=args.collection)
    embedder = OpenRouterEmbedder(model=args.model)
    progress_path = Path(args.directory) / ".toolkit_progress.json" if args.resume else None
    stats = ingest(
        source=Path(args.directory),
        store=store,
        embedder=embedder,
        chunk_size=args.chunk_size,
        batch_size=args.batch_size,
        file_glob=args.glob,
        resume=args.resume,
        progress_path=progress_path,
    )
    print(
        f"Ingested {stats.files_processed} files / {stats.chunks_stored} chunks "
        f"into {store.collection_name}"
    )


def _run_search(args) -> None:
    from toolkit.embedders.openrouter import OpenRouterEmbedder
    from toolkit.pipeline import search
    from toolkit.stores.chroma import ChromaStore

    store = ChromaStore(path=args.db_path, collection_name=args.collection)
    embedder = OpenRouterEmbedder(model=args.model)
    results = search(store=store, embedder=embedder, query=args.query, n_results=args.n_results)
    if not results:
        print("(no results)")
        return
    for r in results:
        print(f"- {r.doc_id}  ({r.distance:.3f})")
        snippet = r.text.replace("\n", " ")
        print(f"    {snippet[:200]}")


def _run_info(args) -> None:
    from toolkit.stores.chroma import ChromaStore

    store = ChromaStore(path=args.db_path, collection_name=args.collection)
    print(f"Collection: {store.collection_name}")
    print(f"Database:   {store.path}")
    print(f"Documents:  {store.count()}")


if __name__ == "__main__":
    main()
