"""What a tool factory may need from the runtime hosting it."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from toolkit.tools.specs import ToolSpec


class RuntimeContext(Protocol):
    def store_for(self, spec: ToolSpec): ...
    def embedder_for(self, spec: ToolSpec): ...
    def plugin_dir(self, plugin_name: str) -> Path: ...
    def resolve_subpath(self, subpath: str) -> Path: ...


class RetrievalContext:
    """Minimal RuntimeContext for hosting retrieval tools outside the agent.

    Mirrors RowterRuntime's store_for/embedder_for/plugin_dir/resolve_subpath
    without the chat model, profile, or event machinery.
    """

    def __init__(
        self,
        *,
        registry,
        data_root: Path,
        store_factory=None,
        embedder_factory=None,
    ) -> None:
        self._registry = registry
        self._data_root = Path(data_root)
        self._store_factory = store_factory
        self._embedder_factory = embedder_factory
        self._stores: dict[tuple[str, str], object] = {}
        self._embedder = None

    def store_for(self, spec):
        key = (spec.db_path, spec.collection)
        if key not in self._stores:
            factory = self._store_factory
            if factory is None:
                from toolkit.stores.chroma import ChromaStore

                factory = ChromaStore
            self._stores[key] = factory(
                path=str(self.resolve_subpath(spec.db_path)),
                collection_name=spec.collection,
                create=False,
            )
        return self._stores[key]

    def embedder_for(self, spec):
        if self._embedder is None:
            factory = self._embedder_factory
            if factory is None:
                from toolkit.embedders.openrouter import OpenRouterEmbedder

                factory = OpenRouterEmbedder
            self._embedder = factory()
        return self._embedder

    def plugin_dir(self, plugin_name: str) -> Path:
        return self._registry.get_plugin(plugin_name).directory

    def resolve_subpath(self, subpath: str) -> Path:
        path = Path(subpath)
        return path if path.is_absolute() else self._data_root / path
