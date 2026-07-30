"""Retrieval tools shared by the Rowter agent and the MCP server.

Filled in by subsequent modules: types, specs, config, context,
vector_search, catalog.
"""

from typing import Callable

from toolkit.tools.catalog import (
    build_catalog_list_tool,
    build_catalog_query_tool,
    build_catalog_read_tool,
)
from toolkit.tools.context import RetrievalContext, RuntimeContext
from toolkit.tools.specs import ToolSpec, build_tool_specs
from toolkit.tools.types import ModelUsage, Tool, ToolDefinition
from toolkit.tools.vector_search import (
    VectorSearchResult,
    VectorSearchTool,
    build_vector_search_tool,
)

ToolFactory = Callable[["ToolSpec", "RuntimeContext"], Tool]

RETRIEVAL_TOOL_IMPLS: dict[str, ToolFactory] = {
    "vector-search": build_vector_search_tool,
    "catalog-query": build_catalog_query_tool,
    "catalog-list": build_catalog_list_tool,
    "catalog-read": build_catalog_read_tool,
}

__all__ = [
    "RETRIEVAL_TOOL_IMPLS",
    "ModelUsage",
    "RetrievalContext",
    "RuntimeContext",
    "Tool",
    "ToolDefinition",
    "ToolFactory",
    "ToolSpec",
    "VectorSearchResult",
    "VectorSearchTool",
    "build_catalog_list_tool",
    "build_catalog_query_tool",
    "build_catalog_read_tool",
    "build_tool_specs",
    "build_vector_search_tool",
]
