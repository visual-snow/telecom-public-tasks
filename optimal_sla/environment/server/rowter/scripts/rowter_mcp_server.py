"""Reflective MCP server exposing Rowter's retrieval tools.

Wraps Rowter's existing plugin registry and tool factories so any MCP client
(e.g. task-designer's Claude Code sub-agents) can call the same telecom
retrieval tools the Rowter agent uses: the normative-corpus vector search
(`search_in_3gpp`, `search_in_oran`, ...) and the telecom software catalog
(`catalog_list`, `catalog_read`).

Design:
- It REFLECTS the registry rather than hard-coding tool names: it enumerates
  `all_tool_specs(registry)`, keeps the vector + catalog impls, and re-exposes
  each tool's own JSON schema (`tool.definition().parameters`). New Rowter
  plugins appear here for free.
- Backend gate is build-and-skip: a tool is exposed only if it constructs.
  Catalog tools build from vendored data and always come up. Vector tools open
  a Chroma collection (and need OPENROUTER_API_KEY for query embeddings); until
  the DBs are downloaded they raise at build time and are skipped. So the server
  runs catalog-only today and lights up `search_in_*` automatically once the
  corpus is in place. Skips are logged to stderr with the reason.

Run (under rowter's environment, with the mcp SDK provided on the fly):

    uv run --project /path/to/rowter --with mcp \
        python /path/to/rowter/scripts/rowter_mcp_server.py

stdout is the MCP stdio transport; everything diagnostic goes to stderr.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from rowter._agent.chat_model import OpenRouterChatModel
from rowter._agent.integrations._registry import TOOL_IMPLS
from rowter.profiles import build_default_ui_profile
from rowter.runtime import RowterRuntime
from rowter.tools import ToolSpec, all_tool_specs
from toolkit import PluginRegistry
from toolkit.embedders.openrouter import OpenRouterEmbedder
from toolkit.stores.chroma import ChromaStore

# Only retrieval tools are re-exposed. Control tools (ask_user, save_memory) and
# knowledge-base tools are intentionally left out; an eval-design sub-agent has
# no use for them.
EXPOSED_IMPLS = frozenset(
    {"vector-search", "catalog-list", "catalog-read"}
)

# Result-shaping budget. max_results caps vector scope (narrow/focused/broad)
# and the catalog limit; max_excerpt_chars bounds each returned chunk.
MAX_RESULTS = 5
MAX_EXCERPT_CHARS = 1500


def _log(message: str) -> None:
    print(f"[rowter-mcp] {message}", file=sys.stderr, flush=True)


def _data_root() -> Path:
    """Mutable data root holding the downloaded vector DBs.

    ROWTER_DATA_DIR wins when set (task-designer's .mcp.json sets it). The
    default mirrors the location already used on this machine.
    """
    env_val = os.environ.get("ROWTER_DATA_DIR")
    if env_val:
        return Path(env_val).expanduser()
    return Path.home() / ".local" / "share" / "rowter"


def _build_runtime(data_root: Path) -> tuple[RowterRuntime, list[ToolSpec]]:
    """Construct the runtime exactly the way Rowter does, then return it with
    the vector + catalog specs we intend to expose.

    Both data_root and repo_root point at the same dir so a vector tool's
    db_subpath resolves to where the downloader places the DB.
    """
    registry = PluginRegistry(data_root=data_root, known_impls=frozenset(TOOL_IMPLS))
    specs = [spec for spec in all_tool_specs(registry) if spec.impl in EXPOSED_IMPLS]
    runtime = RowterRuntime(
        profile=build_default_ui_profile(registry),
        tool_specs=all_tool_specs(registry),
        store_factory=ChromaStore,
        embedder_factory=OpenRouterEmbedder,
        chat_model_factory=lambda model: OpenRouterChatModel(model=model),
        repo_root=data_root,
        registry=registry,
    )
    return runtime, specs


def build_exposed_tools(data_root: Path | None = None) -> dict[str, Any]:
    """Build every exposable tool whose backend is ready. Returns {name: tool}.

    A tool that fails to construct (missing Chroma DB, missing API key, bad
    catalog data) is skipped, not fatal: this is the catalog-now / standards-later
    gate. Skips are reported on stderr.
    """
    root = data_root or _data_root()
    # The rowter data root carries a .env (the packaged app and chat server both
    # write the OpenRouter key there). Load it so vector-search query embeddings
    # work without the key having to be in the MCP client's env block.
    env_file = root / ".env"
    if env_file.exists():
        from dotenv import load_dotenv

        load_dotenv(env_file, override=False)
        _log(f"loaded env from {env_file}")
    runtime, specs = _build_runtime(root)
    tools: dict[str, Any] = {}
    for spec in specs:
        if spec.impl != "vector-search":
            pass  # catalog tools have no external dependency to pre-check
        elif not os.environ.get("OPENROUTER_API_KEY"):
            _log(
                f"skip {spec.name}: OPENROUTER_API_KEY not set "
                "(vector search needs query embeddings)"
            )
            continue
        try:
            tool = TOOL_IMPLS[spec.impl](spec, runtime)
        except Exception as exc:  # noqa: BLE001
            # A not-yet-ready backend must skip, never crash the server.
            _log(f"skip {spec.name} ({spec.impl}): {type(exc).__name__}: {exc}")
            continue
        tools[spec.name] = tool
        _log(f"exposed {spec.name} ({spec.impl})")
    if not tools:
        _log(
            "WARNING: no tools exposed; check data_root and OPENROUTER_API_KEY"
        )
    return tools


def _result_payload(result: Any) -> dict[str, Any]:
    """Flatten a VectorSearchResult / CatalogResult to a JSON-able dict.

    Both share {ok, chunks, error}; usage (embedding cost) is dropped as it is
    not useful to the calling sub-agent.
    """
    return {
        "ok": bool(getattr(result, "ok", False)),
        "error": getattr(result, "error", None),
        "chunks": getattr(result, "chunks", []) or [],
    }


async def serve() -> None:
    import json

    import mcp.types as types
    from mcp.server import Server
    from mcp.server.stdio import stdio_server

    tools = build_exposed_tools()
    server: Server = Server("telco")

    @server.list_tools()
    async def _list_tools() -> list[types.Tool]:
        listed: list[types.Tool] = []
        for name, tool in tools.items():
            defn = tool.definition(MAX_RESULTS)
            listed.append(
                types.Tool(
                    name=name,
                    description=defn.description,
                    inputSchema=defn.parameters,
                )
            )
        return listed

    @server.call_tool()
    async def _call_tool(
        name: str, arguments: dict[str, Any]
    ) -> list[types.TextContent]:
        tool = tools.get(name)
        if tool is None:
            payload = {"ok": False, "error": f"unknown tool {name!r}", "chunks": []}
        else:
            try:
                result = tool.call(
                    arguments or {},
                    max_results=MAX_RESULTS,
                    max_excerpt_chars=MAX_EXCERPT_CHARS,
                )
                payload = _result_payload(result)
            except Exception as exc:  # noqa: BLE001
                payload = {
                    "ok": False,
                    "error": f"{type(exc).__name__}: {exc}",
                    "chunks": [],
                }
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        return [types.TextContent(type="text", text=text)]

    _log(f"serving {len(tools)} tool(s) over stdio: {sorted(tools)}")
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


def main() -> None:
    import asyncio

    asyncio.run(serve())


if __name__ == "__main__":
    main()
