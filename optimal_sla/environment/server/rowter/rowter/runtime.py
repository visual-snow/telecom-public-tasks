from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from toolkit import PluginRegistry

from rowter._agent.integrations._registry import TOOL_IMPLS
from rowter._agent.integrations.rag import VectorSearchTool
from rowter._agent.tools import Tool

from rowter.profiles import AgentProfile
from rowter.trace import ToolDefinitionSnapshot
from rowter.tools import ToolSpec


class UnknownToolImplError(ValueError):
    pass


def _health_error_types() -> tuple[type[BaseException], ...]:
    from toolkit.stores.errors import VectorStoreError

    try:
        from chromadb.errors import ChromaError
    except ImportError:
        return (VectorStoreError,)
    return (VectorStoreError, ChromaError)


class RowterRuntime:
    def __init__(
        self,
        *,
        profile: AgentProfile,
        tool_specs: list[ToolSpec] | tuple[ToolSpec, ...],
        store_factory: Callable[..., Any],
        embedder_factory: Callable[[], Any],
        chat_model_factory: Callable[[str], Any],
        repo_root: Path | None = None,
        registry: PluginRegistry | None = None,
        extra_tools: Sequence[Tool] = (),
    ) -> None:
        self.profile = profile
        self._tool_specs = {spec.name: spec for spec in tool_specs}
        self._store_factory = store_factory
        self._embedder_factory = embedder_factory
        self._chat_model_factory = chat_model_factory
        self._repo_root = repo_root or Path.cwd()
        self._registry = registry
        self._stores: dict[tuple[str, str], Any] = {}
        self._embedder: Any | None = None
        self._tools: dict[str, Tool] = {}
        self._extra_tools: dict[str, Tool] = {tool.name: tool for tool in extra_tools}

    def describe_tools(self) -> list[dict[str, str]]:
        return [
            {
                "name": spec.name,
                "label": spec.label,
                "description": spec.description,
                "corpus": spec.corpus,
            }
            for spec in self.active_specs()
        ]

    def active_specs(self) -> list[ToolSpec]:
        # Extra tools (injected at construction) are excluded: they have no ToolSpec.
        return [
            self._tool_specs[name]
            for name in self.profile.tool_names
            if name not in self._extra_tools
        ]

    def health(self) -> dict[str, Any]:
        specs = self.active_specs()
        tools = []
        for spec in specs:
            if spec.impl != "vector-search":
                tools.append(
                    {
                        "name": spec.name,
                        "label": spec.label,
                        "collection": "",
                        "db_path": "",
                        "chunks": 0,
                        "ok": True,
                        "error": None,
                    }
                )
                continue
            try:
                store = self.store_for(spec)
                chunks = store.count()
                ok = True
                error = None
            except _health_error_types() as exc:
                chunks = 0
                ok = False
                error = str(exc)
            tools.append(
                {
                    "name": spec.name,
                    "label": spec.label,
                    "collection": spec.collection,
                    "db_path": str(self._resolve_db_path(spec)),
                    "chunks": chunks,
                    "ok": ok,
                    "error": error,
                }
            )
        return {"profile": self.profile.id, "tools": tools}

    def chat_model(self, model: str | None = None):
        model_id = model or self.profile.default_model
        self.validate_model(model_id)
        return self._chat_model_factory(model_id)

    def tools(self, enabled_tools: set[str] | None = None) -> list[Tool]:
        specs = self._resolve_specs(enabled_tools)
        built = [self._tool_for(spec) for spec in specs]
        extras = [
            self._extra_tools[name]
            for name in self.profile.tool_names
            if name in self._extra_tools
            and (enabled_tools is None or name in enabled_tools)
        ]
        return built + extras

    def vector_tools(self, enabled_tools: set[str] | None = None) -> list[VectorSearchTool]:
        """Backward-compatible accessor. Returns only vector-kind tools."""
        return [
            tool for tool in self.tools(enabled_tools)
            if isinstance(tool, VectorSearchTool)
        ]

    def tool_definition_snapshots(
        self,
        *,
        enabled_tools: set[str] | None = None,
        max_results: int | None = None,
    ) -> list[ToolDefinitionSnapshot]:
        specs = self._resolve_specs(enabled_tools)
        tools = [self._tool_for(spec) for spec in specs]
        return [
            ToolDefinitionSnapshot(
                name=spec.name,
                description=spec.description,
                parameters=tool.definition(max_results or self.profile.max_results).parameters,
                corpus=spec.corpus,
                db_path=spec.db_path,
                collection=spec.collection,
            )
            for spec, tool in zip(specs, tools, strict=True)
        ]

    def known_tool_names(self) -> set[str]:
        spec_names = {spec.name for spec in self.active_specs()}
        extra_names = {
            name for name in self._extra_tools if name in self.profile.tool_names
        }
        return spec_names | extra_names

    def validate_enabled_tools(self, enabled_tools: set[str] | None) -> None:
        if enabled_tools is None:
            return
        unknown = enabled_tools - self.known_tool_names()
        if unknown:
            raise ValueError(f"unknown tool(s): {sorted(unknown)}")

    def validate_model(self, model: str) -> None:
        if model not in self.profile.allowed_models:
            raise ValueError(f"Unsupported model: {model}")

    def _resolve_specs(self, enabled_tools: set[str] | None = None) -> list[ToolSpec]:
        specs = self.active_specs()
        self.validate_enabled_tools(enabled_tools)
        if enabled_tools is not None:
            specs = [spec for spec in specs if spec.name in enabled_tools]
        # Pre-validate impls before any tool construction so an unknown impl
        # can't leave partial side effects (store/embedder factory calls)
        # behind. Test contract; do not move into _tool_for.
        for spec in specs:
            if spec.impl not in TOOL_IMPLS:
                raise UnknownToolImplError(
                    f"Unknown tool impl {spec.impl!r} for plugin {spec.plugin!r} "
                    f"tool {spec.name!r}"
                )
        return specs

    def _tool_for(self, spec: ToolSpec) -> Tool:
        if spec.name in self._tools:
            return self._tools[spec.name]
        factory = TOOL_IMPLS.get(spec.impl)
        if factory is None:
            raise UnknownToolImplError(
                f"Unknown tool impl {spec.impl!r} for plugin {spec.plugin!r} "
                f"tool {spec.name!r}"
            )
        self._tools[spec.name] = factory(spec, self)
        return self._tools[spec.name]

    def store_for(self, spec: ToolSpec):
        key = (spec.db_path, spec.collection)
        if key not in self._stores:
            self._stores[key] = self._store_factory(
                path=str(self._resolve_db_path(spec)),
                collection_name=spec.collection,
                create=False,
            )
        return self._stores[key]

    def embedder_for(self, spec: ToolSpec):
        if self._embedder is None:
            self._embedder = self._embedder_factory()
        return self._embedder

    def plugin_dir(self, plugin_name: str) -> Path:
        if self._registry is None:
            raise RuntimeError(
                "RowterRuntime was constructed without a PluginRegistry; "
                f"cannot resolve directory for plugin {plugin_name!r}."
            )
        return self._registry.get_plugin(plugin_name).directory

    def resolve_subpath(self, subpath: str) -> Path:
        path = Path(subpath)
        return path if path.is_absolute() else self._repo_root / path

    def _resolve_db_path(self, spec: ToolSpec) -> Path:
        return self.resolve_subpath(spec.db_path)
