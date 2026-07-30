"""Catalog plugin integration: CatalogQueryTool, CatalogListTool, CatalogReadTool."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from .fts import FtsCatalogBackend
from .qmd import QmdCatalogBackend
from .tool import CatalogListTool, CatalogQueryTool, CatalogReadTool

if TYPE_CHECKING:
    from toolkit.tools.context import RuntimeContext
    from toolkit.tools.specs import ToolSpec

__all__ = [
    "CatalogListTool",
    "CatalogQueryTool",
    "CatalogReadTool",
    "FtsCatalogBackend",
    "QmdCatalogBackend",
    "build_catalog_list_tool",
    "build_catalog_query_tool",
    "build_catalog_read_tool",
]


def _resolve_data_subpath(spec: ToolSpec, ctx: RuntimeContext) -> str:
    return str(ctx.plugin_dir(spec.plugin) / spec.config["data_subpath"])


def build_catalog_query_tool(spec: ToolSpec, ctx: RuntimeContext) -> CatalogQueryTool:
    # In-process SQLite FTS5 retrieval: no `qmd` binary, no subprocess, no
    # per-request index rebuild. QmdCatalogBackend stays available (and tested)
    # but is off the hot path. index_subpath/index_name are qmd-only config and
    # are not read by the FTS backend.
    data_subpath = _resolve_data_subpath(spec, ctx)
    data_dir = Path(data_subpath)
    backend = FtsCatalogBackend(
        data_dir=data_dir,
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
