"""Pure-logic tests for the sandbox retrieval server.

Loads environment/server/server.py by path: it is a standalone script, not
part of the optimal_sla package, and its mcp/chromadb/httpx imports are
lazy, so the helpers under test import without those dependencies.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

SERVER_PATH = Path(__file__).parents[1] / "environment" / "server" / "server.py"
_spec = importlib.util.spec_from_file_location("retrieval_server", SERVER_PATH)
assert _spec is not None and _spec.loader is not None
srv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(srv)


class FakeCollection:
    def __init__(self) -> None:
        self.last_n_results: int | None = None

    def query(self, *, query_embeddings, n_results, include):
        self.last_n_results = n_results
        return {
            "ids": [["ts_22_261.md::chunk_3", "other::chunk_0"]],
            "documents": [["x" * 2000, "short text"]],
            "metadatas": [[{"heading": "7.1"}, {"source": "TS 22.104"}]],
            "distances": [[0.25, 1.4]],
        }


def test_run_query_rejects_empty_query() -> None:
    payload = srv.run_query(FakeCollection(), {"query": "  ", "scope": "narrow"})
    assert payload == {"ok": False, "error": "query must be a non-empty string", "chunks": []}


def test_run_query_rejects_unknown_scope() -> None:
    payload = srv.run_query(FakeCollection(), {"query": "latency", "scope": "huge"})
    assert payload["ok"] is False
    assert "scope must be one of" in payload["error"]


def test_run_query_shapes_chunks_and_maps_scope() -> None:
    collection = FakeCollection()
    payload = srv.run_query(
        collection, {"query": "URLLC latency", "scope": "narrow"}, embed=lambda q: [0.0]
    )
    assert collection.last_n_results == 2
    assert payload["ok"] is True

    first, second = payload["chunks"]
    assert first["id"] == "ts_22_261.md::chunk_3"
    assert len(first["text_excerpt"]) == srv.MAX_EXCERPT_CHARS
    assert first["text_excerpt"].endswith("...")
    assert first["source"] == "ts_22_261.md"  # doc-id prefix fallback
    assert first["heading"] == "7.1"
    assert first["similarity"] == 0.75

    assert second["source"] == "TS 22.104"  # explicit metadata wins
    assert second["heading"] is None
    assert second["similarity"] == 0.0  # 1 - 1.4 clamps to zero
