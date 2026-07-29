from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from toolkit import PluginRegistry

from rowter._agent.chat_model import ToolDefinition  # noqa: F401 — public re-export
from rowter._agent.tools import Tool  # noqa: F401 — public re-export

from rowter._agent.integrations.memory.save_memory import (
    _DESCRIPTION as _SAVE_MEMORY_DESCRIPTION,
)

_CONTROL_TOOL_NAMES = {"ask_user", "save_memory"}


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


_ASK_USER_DESCRIPTION = (
    "Ask the user a clarifying question when retrieval is insufficient or "
    "the user's intent is ambiguous in a way no single search can resolve. "
    "Use sparingly and only after at least one search."
)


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


def _control_tool_specs() -> tuple[ToolSpec, ...]:
    return (ASK_USER_TOOL_SPEC, SAVE_MEMORY_TOOL_SPEC)


def all_tool_specs(
    registry: PluginRegistry, knowledge_root: Path | str | None = None
) -> tuple[ToolSpec, ...]:
    plugin_specs = tuple(
        spec for spec in build_tool_specs(registry)
        if spec.name not in _CONTROL_TOOL_NAMES
    )
    kb_specs: tuple[ToolSpec, ...] = ()
    if knowledge_root is not None:
        # Lazy import: rowter.knowledge imports ToolSpec from this module, so
        # importing knowledge_tool_specs at module load would create a cycle.
        from rowter.knowledge import knowledge_tool_specs

        kb_specs = knowledge_tool_specs(knowledge_root)
    return _control_tool_specs() + plugin_specs + kb_specs


ASK_USER_TOOL_SPEC = ToolSpec(
    name="ask_user",
    impl="ask-user",
    label="Ask User",
    description=_ASK_USER_DESCRIPTION,
    config={},
    plugin="__control__",
)

SAVE_MEMORY_TOOL_SPEC = ToolSpec(
    name="save_memory",
    impl="save-memory",
    label="Save Memory",
    description=_SAVE_MEMORY_DESCRIPTION,
    config={},
    plugin="__control__",
)

