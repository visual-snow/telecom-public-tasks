"""ToolSpec — one manifest tool entry, flattened — and the registry reflection.

Moved from rowter/tools.py. rowter adds its own control/knowledge specs on
top via rowter.tools.all_tool_specs.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from toolkit.plugins import PluginRegistry


@dataclass(frozen=True)
class ToolSpec:
    name: str
    impl: str
    label: str
    description: str
    config: dict[str, Any]
    plugin: str

    @property
    def collection(self) -> str:
        return str(self.config.get("collection", ""))

    @property
    def db_path(self) -> str:
        return str(self.config.get("db_subpath", ""))

    @property
    def corpus(self) -> str:
        corpus = self.config.get("corpus")
        if corpus is not None:
            return str(corpus)
        db_subpath = self.config.get("db_subpath")
        if db_subpath:
            return Path(str(db_subpath)).name
        return ""


def build_tool_specs(registry: PluginRegistry) -> tuple[ToolSpec, ...]:
    specs: list[ToolSpec] = []
    for plugin in registry.list_plugins():
        specs.extend(
            ToolSpec(
                name=tool.name,
                impl=tool.impl,
                label=tool.label,
                description=tool.description,
                config=dict(tool.config),
                plugin=plugin.manifest.name,
            )
            for tool in plugin.manifest.tools
        )
    return tuple(specs)
