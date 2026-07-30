"""Reflective MCP server exposing Rowter's retrieval tools over stdio.

Enumerates the rowter-plugins registry via toolkit and re-exposes the
vector-search and catalog tools to any MCP client. Reflection means new
plugins appear with no server change. Backend gate is build-and-skip: a
tool is exposed only if it constructs — catalog tools build from vendored
data and always come up; vector tools need a downloaded Chroma DB and
OPENROUTER_API_KEY, and light up automatically once both exist. Skips are
logged to stderr.

stdout is the MCP stdio transport; all diagnostics go to stderr.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from toolkit import PluginRegistry
from toolkit.tools import RETRIEVAL_TOOL_IMPLS, RetrievalContext, build_tool_specs
from toolkit.tools.specs import ToolSpec
from toolkit.tools.types import Tool

from rowter_mcp.schema_lint import SchemaLintError, assert_codex_safe

# Result-shaping budget. max_results caps vector scope (narrow/focused/broad)
# and the catalog limit; max_excerpt_chars bounds each returned chunk.
MAX_RESULTS = 5
MAX_EXCERPT_CHARS = 1500

# Every tool returns {ok, chunks[, error]}; error is present only on failure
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
    print(f"[rowter-mcp] {message}", file=sys.stderr, flush=True)


def data_root() -> Path:
    """Mutable data root holding downloaded vector DBs and catalog indexes.

    ROWTER_DATA_DIR wins when set; the default matches the Rowter app's
    location so the MCP server shares already-downloaded corpora.
    """
    env_val = os.environ.get("ROWTER_DATA_DIR")
    if env_val:
        return Path(env_val).expanduser()
    return Path.home() / ".local" / "share" / "rowter"


@dataclass(frozen=True)
class ExposedTool:
    spec: ToolSpec
    tool: Tool


def build_exposed_tools(data_root: Path) -> dict[str, ExposedTool]:
    """Build every exposable tool whose backend is ready. Skips are logged."""
    env_file = data_root / ".env"
    if env_file.exists():
        from dotenv import load_dotenv

        load_dotenv(env_file, override=False)
        _log(f"loaded env from {env_file}")

    registry = PluginRegistry(
        data_root=data_root, known_impls=frozenset(RETRIEVAL_TOOL_IMPLS)
    )
    ctx = RetrievalContext(registry=registry, data_root=data_root)
    exposed: dict[str, ExposedTool] = {}
    for spec in build_tool_specs(registry):
        if spec.impl not in RETRIEVAL_TOOL_IMPLS:
            continue
        if spec.impl == "vector-search" and not os.environ.get("OPENROUTER_API_KEY"):
            _log(f"skip {spec.name}: OPENROUTER_API_KEY not set")
            continue
        try:
            tool = RETRIEVAL_TOOL_IMPLS[spec.impl](spec, ctx)
            assert_codex_safe(tool.definition(MAX_RESULTS).parameters)
        except SchemaLintError as exc:
            _log(f"skip {spec.name}: schema not strict-safe: {exc}")
            continue
        except Exception as exc:  # noqa: BLE001 — build boundary: a not-yet-ready backend must skip, never crash the server.
            _log(f"skip {spec.name} ({spec.impl}): {type(exc).__name__}: {exc}")
            continue
        exposed[spec.name] = ExposedTool(spec=spec, tool=tool)
        _log(f"exposed {spec.name} ({spec.impl})")
    if not exposed:
        _log("WARNING: no tools exposed; check ROWTER_DATA_DIR and OPENROUTER_API_KEY")
    return exposed


def _result_payload(result: Any) -> dict[str, Any]:
    """Flatten a VectorSearchResult / CatalogResult to the RESULT_SCHEMA shape."""
    payload: dict[str, Any] = {
        "ok": bool(getattr(result, "ok", False)),
        "chunks": list(getattr(result, "chunks", []) or []),
    }
    error = getattr(result, "error", None)
    if error is not None:
        payload["error"] = str(error)
    return payload


def build_server(exposed: dict[str, ExposedTool]):
    import mcp.types as types
    from mcp.server import Server

    server: Server = Server("telco")

    @server.list_tools()
    async def _list_tools() -> list[types.Tool]:
        listed: list[types.Tool] = []
        for name, entry in exposed.items():
            defn = entry.tool.definition(MAX_RESULTS)
            listed.append(
                types.Tool(
                    name=name,
                    title=entry.spec.label or name,
                    description=defn.description,
                    inputSchema=defn.parameters,
                    outputSchema=RESULT_SCHEMA,
                    annotations=types.ToolAnnotations(
                        title=entry.spec.label or name,
                        readOnlyHint=True,
                        destructiveHint=False,
                        idempotentHint=True,
                        openWorldHint=False,
                    ),
                )
            )
        return listed

    @server.call_tool()
    async def _call_tool(name: str, arguments: dict[str, Any]):
        entry = exposed.get(name)
        if entry is None:
            payload: dict[str, Any] = {
                "ok": False, "error": f"unknown tool {name!r}", "chunks": [],
            }
        else:
            try:
                result = entry.tool.call(
                    arguments or {},
                    max_results=MAX_RESULTS,
                    max_excerpt_chars=MAX_EXCERPT_CHARS,
                )
                payload = _result_payload(result)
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

    exposed = build_exposed_tools(data_root())
    server = build_server(exposed)
    _log(f"serving {len(exposed)} tool(s) over stdio: {sorted(exposed)}")
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream, write_stream, server.create_initialization_options()
        )
