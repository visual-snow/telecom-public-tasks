"""Catalog plugin integration: CatalogQueryTool, CatalogListTool, CatalogReadTool."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from .qmd import QmdCatalogBackend
from .tool import CatalogListTool, CatalogQueryTool, CatalogReadTool

if TYPE_CHECKING:
    from rowter._agent.integrations._registry import RuntimeContext
    from rowter.tools import ToolSpec

__all__ = [
    "CatalogListTool",
    "CatalogQueryTool",
    "CatalogReadTool",
    "QmdCatalogBackend",
    "build_catalog_list_tool",
    "build_catalog_query_tool",
    "build_catalog_read_tool",
]


def _resolve_data_subpath(spec: ToolSpec, ctx: RuntimeContext) -> str:
    return str(ctx.plugin_dir(spec.plugin) / spec.config["data_subpath"])


def build_catalog_query_tool(spec: ToolSpec, ctx: RuntimeContext) -> CatalogQueryTool:
    data_subpath = _resolve_data_subpath(spec, ctx)
    data_dir = Path(data_subpath)
    index_subpath = str(spec.config["index_subpath"])
    index_dir = ctx.resolve_subpath(index_subpath)
    backend = QmdCatalogBackend(
        data_dir=data_dir,
        index_dir=index_dir,
        index_name=str(spec.config["index_name"]),
        collection=str(spec.config["collection"]),
    )
    return CatalogQueryTool(
        data_subpath=data_subpath,
        backend=backend,
        default_limit=int(spec.config.get("default_limit", 8)),
    )


def build_catalog_list_tool(spec: ToolSpec, ctx: RuntimeContext) -> CatalogListTool:
    return CatalogListTool(data_subpath=_resolve_data_subpath(spec, ctx))


def build_catalog_read_tool(spec: ToolSpec, ctx: RuntimeContext) -> CatalogReadTool:
    return CatalogReadTool(data_subpath=_resolve_data_subpath(spec, ctx))
