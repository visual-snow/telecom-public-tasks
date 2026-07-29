"""Plugin registry: load and validate manifests from a plugins package."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import Any

import jsonschema
import yaml

from toolkit.downloads.huggingface import HuggingFaceSource, download as _hf_download
from toolkit.downloads.storage import (
    bytes_on_disk,
    is_complete,
    mark_complete,
    plugin_data_dir,
)

SUPPORTED_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class ToolEntry:
    name: str
    impl: str
    label: str
    description: str
    config: dict[str, Any]


@dataclass(frozen=True)
class PluginManifest:
    schema_version: int
    name: str
    display_name: str
    description: str
    icon_path: Path
    source: HuggingFaceSource | None
    tools: tuple[ToolEntry, ...]
    writable: bool = False
    schema: dict[str, Any] | None = None
    homepage: str | None = None


@dataclass(frozen=True)
class Plugin:
    directory: Path
    manifest: PluginManifest

    @property
    def schema_version(self) -> int:
        return self.manifest.schema_version

    @property
    def name(self) -> str:
        return self.manifest.name

    @property
    def display_name(self) -> str:
        return self.manifest.display_name

    @property
    def description(self) -> str:
        return self.manifest.description

    @property
    def icon_path(self) -> Path:
        return self.manifest.icon_path

    @property
    def source(self) -> HuggingFaceSource | None:
        return self.manifest.source

    @property
    def homepage(self) -> str | None:
        return self.manifest.homepage

    @property
    def is_vendored(self) -> bool:
        """True when the plugin ships its data in-repo (no remote source)."""
        return self.manifest.source is None

    @property
    def tools(self) -> tuple[ToolEntry, ...]:
        return self.manifest.tools


@dataclass(frozen=True)
class Progress:
    plugin_name: str
    downloaded_bytes: int
    total_bytes: int
    state: str
    error_message: str | None


class PluginNotFoundError(KeyError):
    pass


class PluginValidationError(ValueError):
    pass


class PluginDownloadError(RuntimeError):
    pass


class PluginRegistry:
    """Loads and validates every manifest in the installed plugins package."""

    def __init__(
        self,
        data_root: Path,
        plugins_package: str = "rowter_plugins",
        plugins_root: Path | None = None,
        known_impls: frozenset[str] | None = None,
    ) -> None:
        self._data_root = data_root
        self._plugins_package = plugins_package
        self._plugins_root = plugins_root
        self._known_impls = known_impls
        self._plugins = self._load_all()

    def list_plugins(self) -> list[Plugin]:
        return sorted(self._plugins.values(), key=lambda plugin: plugin.name)

    def get_plugin(self, name: str) -> Plugin:
        try:
            return self._plugins[name]
        except KeyError as exc:
            raise PluginNotFoundError(name) from exc

    def is_ready(self, name: str) -> bool:
        plugin = self.get_plugin(name)
        return is_complete(plugin_dir=self._plugin_dir(plugin))

    async def download_plugin(
        self,
        name: str,
        on_progress: Callable[[Progress], None],
    ) -> None:
        plugin = self.get_plugin(name)
        plugin_dir = self._plugin_dir(plugin)
        source = plugin.source
        total = source.approx_bytes if source is not None else 0

        def emit(state: str, downloaded: int = 0, error: str | None = None) -> None:
            on_progress(
                Progress(
                    plugin_name=name,
                    downloaded_bytes=downloaded,
                    total_bytes=total,
                    state=state,
                    error_message=error,
                )
            )

        if self.is_ready(name):
            emit("complete", downloaded=total)
            return

        if plugin.is_vendored:
            emit("skipped")
            mark_complete(plugin_dir=plugin_dir)
            emit("complete")
            return

        emit("starting")

        try:
            await _hf_download(
                source=source,
                target_dir=plugin_dir.parent,
                on_progress=lambda bytes_downloaded: emit(
                    "downloading", downloaded=bytes_downloaded
                ),
            )
        except Exception as exc:
            emit("error", error=str(exc))
            raise PluginDownloadError(name) from exc

        if bytes_on_disk(plugin_dir=plugin_dir) == 0:
            emit("error", error=f"download completed but no files found in {plugin_dir}")
            raise PluginDownloadError(name)

        mark_complete(plugin_dir=plugin_dir)
        emit("complete", downloaded=total)

    def _plugin_dir(self, plugin: Plugin) -> Path:
        db_subpath = _vector_db_subpath(plugin.manifest)
        if db_subpath is None:
            return self._data_root / plugin.name
        return plugin_data_dir(data_root=self._data_root, db_subpath=db_subpath)

    def _load_all(self) -> dict[str, Plugin]:
        plugins_root, schema_path = _package_resource_paths(
            self._plugins_package,
            plugins_root=self._plugins_root,
        )
        schema = json.loads(schema_path.read_text())

        plugins: dict[str, Plugin] = {}
        tool_names: dict[str, Path] = {}
        for plugin_dir in sorted(path for path in plugins_root.iterdir() if path.is_dir()):
            manifest_path = plugin_dir / "manifest.yaml"
            manifest = _load_manifest(manifest_path, schema)
            if manifest.name in plugins:
                raise PluginValidationError(
                    f"{manifest_path}: duplicate plugin name: {manifest.name}"
                )
            for tool in manifest.tools:
                if tool.name in tool_names:
                    raise PluginValidationError(
                        f"duplicate tool name {tool.name!r}; "
                        f"already declared in {tool_names[tool.name]}; "
                        f"also declared in {manifest_path}"
                    )
                tool_names[tool.name] = manifest_path
            plugins[manifest.name] = Plugin(directory=plugin_dir, manifest=manifest)

        if self._known_impls is not None:
            # error wording mirrors load_manifest(); keep in sync
            for plugin in plugins.values():
                for tool in plugin.tools:
                    if tool.impl not in self._known_impls:
                        raise PluginValidationError(
                            f"{plugin.name}: tool {tool.name!r} declares "
                            f"impl={tool.impl!r} which is not registered. "
                            f"Known impls: {sorted(self._known_impls)}"
                        )

        return plugins


def _package_resource_paths(
    plugins_package: str,
    *,
    plugins_root: Path | None = None,
) -> tuple[Path, Path]:
    try:
        package = import_module(plugins_package)
    except ImportError as exc:
        raise PluginValidationError(
            f"{plugins_package}: could not import plugin package"
        ) from exc

    try:
        package_plugins_root = Path(str(package.PLUGINS_ROOT))
        schema_path = Path(str(package.SCHEMA_PATH))
    except AttributeError as exc:
        raise PluginValidationError(
            f"{plugins_package}: plugin package must export PLUGINS_ROOT and SCHEMA_PATH"
        ) from exc

    resolved_plugins_root = plugins_root or package_plugins_root

    if not resolved_plugins_root.is_dir():
        raise PluginValidationError(
            f"{plugins_package}: PLUGINS_ROOT is not a directory: {resolved_plugins_root}"
        )
    if not schema_path.is_file():
        raise PluginValidationError(
            f"{plugins_package}: SCHEMA_PATH is not a file: {schema_path}"
        )

    return resolved_plugins_root, schema_path


def load_manifest(
    manifest_path: Path,
    *,
    schema: dict[str, Any] | None = None,
    known_impls: frozenset[str] | None = None,
) -> PluginManifest:
    """Parse a plugin/KB manifest YAML into a PluginManifest.

    Args:
        manifest_path: Path to ``manifest.yaml``.
        schema: Official JSON schema dict for structural validation.  When
            *None* (the KB path), ``jsonschema`` validation is skipped so that
            KB manifests — which omit fields required by the official schema —
            still parse cleanly.
        known_impls: When provided, every tool's ``impl`` must be a member.
            Raises ``PluginValidationError`` otherwise.
    """
    try:
        raw = yaml.safe_load(manifest_path.read_text())
    except yaml.YAMLError as exc:
        raise PluginValidationError(f"{manifest_path}: invalid YAML: {exc}") from exc

    if (
        isinstance(raw, dict)
        and "schema_version" in raw
        and raw["schema_version"] != SUPPORTED_SCHEMA_VERSION
    ):
        raise PluginValidationError(
            f"{manifest_path}: schema_version={raw['schema_version']} is unsupported. "
            f"This toolkit supports schema_version={SUPPORTED_SCHEMA_VERSION}; "
            "upgrade toolkit or install a compatible rowter-plugins package."
        )

    if schema is not None:
        try:
            jsonschema.validate(instance=raw, schema=schema)
        except jsonschema.ValidationError as exc:
            pointer = "/" + "/".join(str(part) for part in exc.absolute_path)
            raise PluginValidationError(
                f"{manifest_path}: schema violation at {pointer}: {exc.message}"
            ) from exc

    source_raw = raw.get("source")
    homepage = raw.get("homepage")
    source_subpath = source_raw["subpath"] if source_raw is not None else None
    try:
        tools = tuple(
            ToolEntry(
                name=tool["name"],
                impl=tool["impl"],
                label=tool["label"],
                description=tool["description"],
                config=dict(tool["config"]),
            )
            for tool in raw["tools"]
        )
    except KeyError as exc:
        raise PluginValidationError(
            f"{manifest_path}: missing required field: {exc}"
        ) from exc

    if source_subpath is not None:
        db_subpaths = _vector_db_subpaths_from_tools(tools)
        if len(db_subpaths) != 1:
            raise PluginValidationError(
                f"{manifest_path}: source-backed plugins must declare exactly one "
                "vector-search tool with a nonempty config.db_subpath; "
                f"found {len(db_subpaths)}"
            )
        db_subpath = db_subpaths[0]
        if Path(db_subpath).name != source_subpath:
            raise PluginValidationError(
                f"{manifest_path}: tools[].config.db_subpath final path component "
                f"must match source.subpath ({db_subpath!r} vs {source_subpath!r})"
            )

    if known_impls is not None:
        plugin_name = raw.get("name", str(manifest_path))
        for tool in tools:
            if tool.impl not in known_impls:
                raise PluginValidationError(
                    f"{plugin_name}: tool {tool.name!r} declares "
                    f"impl={tool.impl!r} which is not registered. "
                    f"Known impls: {sorted(known_impls)}"
                )

    try:
        return PluginManifest(
            schema_version=raw["schema_version"],
            name=raw["name"],
            display_name=raw["display_name"],
            description=raw["description"],
            icon_path=(manifest_path.parent / raw["icon"].removeprefix("./")).resolve(),
            source=(
                HuggingFaceSource(
                    type=source_raw["type"],
                    repo=source_raw["repo"],
                    subpath=source_raw["subpath"],
                    approx_bytes=source_raw.get("approx_bytes", 0),
                )
                if source_raw is not None
                else None
            ),
            tools=tools,
            homepage=homepage,
            writable=bool(raw.get("writable", False)),
            schema=raw.get("schema"),
        )
    except KeyError as exc:
        raise PluginValidationError(
            f"{manifest_path}: missing required field: {exc}"
        ) from exc


def _load_manifest(manifest_path: Path, schema: dict[str, Any]) -> PluginManifest:
    """Internal adapter: parse an official plugin manifest with jsonschema validation.

    Delegates to ``load_manifest`` with the official schema; the impl-check is
    handled separately by ``PluginRegistry._load_all`` so ``known_impls`` is not
    passed here.
    """
    return load_manifest(manifest_path, schema=schema)


def _vector_db_subpath(manifest: PluginManifest) -> str | None:
    return _vector_db_subpath_from_tools(manifest.tools)


def _vector_db_subpath_from_tools(tools: tuple[ToolEntry, ...]) -> str | None:
    return next(iter(_vector_db_subpaths_from_tools(tools)), None)


def _vector_db_subpaths_from_tools(tools: tuple[ToolEntry, ...]) -> tuple[str, ...]:
    db_subpaths: list[str] = []
    for tool in tools:
        if tool.impl == "vector-search":
            db_subpath = tool.config.get("db_subpath")
            if isinstance(db_subpath, str) and db_subpath:
                db_subpaths.append(db_subpath)
    return tuple(db_subpaths)
