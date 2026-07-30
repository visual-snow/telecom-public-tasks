"""Stdio MCP server for the optimal_sla retrieval sandbox.

One tool over one corpus: ``search_in_3gpp_requirements``, vector search
over the 3GPP service-requirements Chroma collection baked into the image
at /opt/telco/corpus. Query embeddings go through OpenRouter, so the server
refuses to start without OPENROUTER_API_KEY rather than serving a tool that
cannot answer; a missing corpus fails at startup the same way.

stdout is the MCP stdio transport; all diagnostics go to stderr.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

TOOL_NAME = "search_in_3gpp_requirements"
TOOL_TITLE = "3GPP Requirements"
COLLECTION = "3gpp-requirements-rt"
DB_SUBPATH = "vector_dbs/3gpp_requirements"

EMBEDDING_MODEL = "openai/text-embedding-3-small"
EMBEDDINGS_URL = "https://openrouter.ai/api/v1/embeddings"
EMBEDDING_TIMEOUT_S = 30.0

# Scope label -> chunk count returned. The corpus is 546 chunks; five is
# already a broad slice of it, so "broad" caps at five rather than ten.
SCOPE_TO_N = {"narrow": 2, "focused": 5, "broad": 5}
MAX_EXCERPT_CHARS = 1500

TOOL_DESCRIPTION = (
    "Search 3GPP service requirement specifications for the quantitative "
    "targets a service class implies: per-UE experienced data rates by "
    "deployment scenario, end-to-end latency budgets, and reliability and "
    "availability figures. Covers TS 22.261 (5G system service requirements), "
    "TS 22.104 (cyber-physical control in vertical domains) and TS 22.186 "
    "(enhanced V2X). Use this when you need the number a requirement demands "
    "rather than how a protocol works. Returns ranked chunks with text "
    "excerpts and source metadata.\n\n"
    "Choose `scope` based on what the question demands. The model picks the "
    "label; the runtime caps the actual chunk count (2/5/5 for "
    "narrow/focused/broad)."
)

INPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "query": {"type": "string", "description": "Search query text."},
        "scope": {
            "type": "string",
            "enum": ["narrow", "focused", "broad"],
            "description": (
                "How wide to cast the net. Choose by what the question demands:\n"
                "- narrow (2 chunks): one specific fact - definition of a "
                "single term, value of a single flag.\n"
                "- focused (5 chunks): bounded topic - how one feature works, "
                "comparing two options.\n"
                "- broad (5 chunks): exploratory or multi-aspect - overviews, "
                "surveys, open-ended explanations."
            ),
        },
    },
    "required": ["query", "scope"],
}

# Every call returns {ok, chunks[, error]}; error is present only on failure
# (no nullable unions — strict clients reject them).
RESULT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["ok", "chunks"],
    "properties": {
        "ok": {"type": "boolean"},
        "error": {"type": "string"},
        "chunks": {
            "type": "array",
            "items": {"type": "object", "additionalProperties": True},
        },
    },
}


def _log(message: str) -> None:
    print(f"[retrieval-mcp] {message}", file=sys.stderr, flush=True)


def corpus_dir() -> Path:
    return Path(os.environ.get("TELCO_CORPUS_DIR", "/opt/telco/corpus"))


def embed_query(query: str) -> list[float]:
    import httpx

    response = httpx.post(
        EMBEDDINGS_URL,
        headers={
            "Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}",
            "Content-Type": "application/json",
        },
        json={"model": EMBEDDING_MODEL, "input": [query]},
        timeout=EMBEDDING_TIMEOUT_S,
    )
    response.raise_for_status()
    return response.json()["data"][0]["embedding"]


def open_collection():
    import chromadb
    from chromadb.config import Settings

    client = chromadb.PersistentClient(
        path=str(corpus_dir() / DB_SUBPATH),
        settings=Settings(anonymized_telemetry=False),
    )
    return client.get_collection(COLLECTION)


def shape_chunk(
    doc_id: str, text: str, metadata: dict[str, Any], distance: float
) -> dict[str, Any]:
    if len(text) > MAX_EXCERPT_CHARS:
        text = text[: MAX_EXCERPT_CHARS - 3].rstrip() + "..."
    source = metadata.get("source") or metadata.get("title")
    if not source:
        head, _, _ = doc_id.partition("::")
        source = head or doc_id
    return {
        "id": doc_id,
        "text_excerpt": text,
        "source": str(source),
        "heading": metadata.get("heading") or None,
        "similarity": max(0.0, min(1.0, 1.0 - distance)),
        "metadata": metadata,
    }


def run_query(collection, arguments: dict[str, Any], embed=embed_query) -> dict[str, Any]:
    query = str(arguments.get("query", "")).strip()
    if not query:
        return {"ok": False, "error": "query must be a non-empty string", "chunks": []}
    scope = arguments.get("scope")
    if scope not in SCOPE_TO_N:
        return {"ok": False, "error": f"scope must be one of {sorted(SCOPE_TO_N)}", "chunks": []}
    results = collection.query(
        query_embeddings=[embed(query)],
        n_results=SCOPE_TO_N[scope],
        include=["documents", "metadatas", "distances"],
    )
    chunks = [
        shape_chunk(doc_id, doc, meta, dist)
        for doc_id, doc, meta, dist in zip(
            results["ids"][0],
            results["documents"][0],
            results["metadatas"][0],
            results["distances"][0],
        )
    ]
    return {"ok": True, "chunks": chunks}


def build_server(collection):
    import mcp.types as types
    from mcp.server import Server

    server: Server = Server("telco")

    @server.list_tools()
    async def _list_tools() -> list[types.Tool]:
        return [
            types.Tool(
                name=TOOL_NAME,
                title=TOOL_TITLE,
                description=TOOL_DESCRIPTION,
                inputSchema=INPUT_SCHEMA,
                outputSchema=RESULT_SCHEMA,
                annotations=types.ToolAnnotations(
                    title=TOOL_TITLE,
                    readOnlyHint=True,
                    destructiveHint=False,
                    idempotentHint=True,
                    openWorldHint=False,
                ),
            )
        ]

    @server.call_tool()
    async def _call_tool(name: str, arguments: dict[str, Any]):
        if name != TOOL_NAME:
            payload: dict[str, Any] = {
                "ok": False, "error": f"unknown tool {name!r}", "chunks": [],
            }
        else:
            try:
                payload = run_query(collection, arguments or {})
            except Exception as exc:  # noqa: BLE001 — tool boundary: any backend failure becomes a graceful tool error, never a protocol error.
                payload = {
                    "ok": False,
                    "error": f"{type(exc).__name__}: {exc}",
                    "chunks": [],
                }
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        # (content, structured) tuple -> SDK emits text fallback + structuredContent
        # and validates the dict against outputSchema.
        return [types.TextContent(type="text", text=text)], payload

    return server


async def serve() -> None:
    from mcp.server.stdio import stdio_server

    if not os.environ.get("OPENROUTER_API_KEY"):
        _log("FATAL: OPENROUTER_API_KEY not set; query embedding is impossible")
        raise SystemExit(1)
    collection = open_collection()
    server = build_server(collection)
    _log(f"serving {TOOL_NAME} over stdio ({collection.count()} chunks)")
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream, write_stream, server.create_initialization_options()
        )


if __name__ == "__main__":
    import asyncio

    asyncio.run(serve())
