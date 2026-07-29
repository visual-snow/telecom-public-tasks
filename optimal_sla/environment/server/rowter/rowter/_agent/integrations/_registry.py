"""Tool impl registry — maps spec.impl strings to factory functions.

Factories own how to build each tool kind. They take a ToolSpec and a
RuntimeContext (anything that exposes store_for / embedder_for /
plugin_dir) and return a Tool. The runtime's _tool_for dispatch becomes
a one-line lookup; adding a new tool kind never touches the dispatch
site.

The previous shape held tool *classes* and the runtime's dispatch had
to special-case the one tool whose __init__ required injected deps
(VectorSearchTool). That collapsed the moment a third constructor shape
landed (catalog tools need data_subpath). Factories per impl push
construction concerns to where each tool kind already lives.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Callable, Protocol

from rowter._agent.integrations.catalog import (
    build_catalog_list_tool,
    build_catalog_query_tool,
    build_catalog_read_tool,
)
from rowter._agent.integrations.communication.ask_user import build_ask_user_tool
from rowter._agent.integrations.knowledge_tools import (
    build_kb_list_pages_tool,
    build_kb_qmd_search_tool,
    build_kb_read_index_tool,
    build_kb_read_page_tool,
    build_kb_write_page_tool,
)
from rowter._agent.integrations.memory.save_memory import build_save_memory_tool
from rowter._agent.integrations.rag import build_vector_search_tool
from rowter._agent.tools import Tool

if TYPE_CHECKING:
    from rowter.tools import ToolSpec


class RuntimeContext(Protocol):
    """What a tool factory may need from the runtime hosting it.

    The runtime satisfies this Protocol structurally; factories type
    against this interface so each tool module stays unaware of the
    concrete RowterRuntime class.
    """

    def store_for(self, spec: ToolSpec): ...
    def embedder_for(self, spec: ToolSpec): ...
    def plugin_dir(self, plugin_name: str) -> Path: ...
    def resolve_subpath(self, subpath: str) -> Path: ...


ToolFactory = Callable[["ToolSpec", RuntimeContext], Tool]


TOOL_IMPLS: dict[str, ToolFactory] = {
    "vector-search": build_vector_search_tool,
    "ask-user": build_ask_user_tool,
    "save-memory": build_save_memory_tool,
    "catalog-query": build_catalog_query_tool,
    "catalog-list": build_catalog_list_tool,
    "catalog-read": build_catalog_read_tool,
    "kb-list-pages": build_kb_list_pages_tool,
    "kb-qmd-search": build_kb_qmd_search_tool,
    "kb-read-index": build_kb_read_index_tool,
    "kb-read-page": build_kb_read_page_tool,
    "kb-write-page": build_kb_write_page_tool,
}

__all__ = ["RuntimeContext", "ToolFactory", "TOOL_IMPLS"]
