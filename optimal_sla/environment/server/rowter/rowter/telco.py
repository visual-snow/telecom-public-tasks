from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from rowter._agent.chat_model import ChatModel, OpenRouterChatModel
from rowter._agent.integrations._registry import TOOL_IMPLS
from rowter._agent.tools import Tool
from toolkit import PluginRegistry
from toolkit.embedders.openrouter import OpenRouterEmbedder
from toolkit.stores.chroma import ChromaStore

from rowter.agent import RowterAgent
from rowter.profiles import AgentProfile, build_default_ui_profile
from rowter.runtime import RowterRuntime
from rowter.tools import ToolSpec, all_tool_specs


def build_rowter(
    registry: PluginRegistry,
    *,
    profile: AgentProfile | None = None,
    repo_root: Path | None = None,
    default_model: str | None = None,
    allowed_models: frozenset[str] | None = None,
    chat_model_factory: Callable[[str], ChatModel] | None = None,
    extra_tools: Sequence[Tool] = (),
) -> RowterAgent:
    kb_specs: tuple[ToolSpec, ...] = ()
    if repo_root is not None:
        # Lazy import: rowter.knowledge imports ToolSpec from rowter.tools, so a
        # module-level import here would create a cycle.
        from rowter.knowledge import knowledge_tool_specs

        kb_specs = knowledge_tool_specs(repo_root)
    kb_names = tuple(spec.name for spec in kb_specs)

    if profile is None:
        profile = build_default_ui_profile(
            registry,
            extra_tool_names=kb_names + tuple(t.name for t in extra_tools),
        )
    elif kb_names:
        # An explicit profile (e.g. the chat server's) carries no KB names; merge
        # them in so active_specs / validate_enabled_tools accept the live KB
        # tools. Keep profile names and tool_specs consistent — adding a name
        # without its spec (or vice versa) makes active_specs KeyError.
        merged = profile.tool_names + tuple(
            name for name in kb_names if name not in profile.tool_names
        )
        profile = replace(profile, tool_names=merged)

    if default_model is not None or allowed_models is not None:
        profile = replace(
            profile,
            default_model=default_model or profile.default_model,
            allowed_models=allowed_models or profile.allowed_models,
        )
    runtime = RowterRuntime(
        profile=profile,
        # control + plugin (+ kb) — concat reuses the single knowledge/ scan above
        # rather than re-scanning via all_tool_specs(..., knowledge_root=repo_root).
        tool_specs=all_tool_specs(registry) + kb_specs,
        store_factory=ChromaStore,
        embedder_factory=OpenRouterEmbedder,
        chat_model_factory=chat_model_factory or (lambda model: OpenRouterChatModel(model=model)),
        repo_root=repo_root,
        registry=registry,
        extra_tools=extra_tools,
    )
    return RowterAgent(runtime=runtime)


def build_telco_rowter(
    *,
    registry: PluginRegistry | None = None,
    profile: AgentProfile | None = None,
    repo_root: Path | None = None,
    default_model: str | None = None,
    allowed_models: frozenset[str] | None = None,
    chat_model_factory: Callable[[str], ChatModel] | None = None,
    extra_tools: Sequence[Tool] = (),
) -> RowterAgent:
    if registry is None:
        data_root = Path(repo_root) if repo_root else Path.cwd()
        registry = PluginRegistry(
            data_root=data_root,
            known_impls=frozenset(TOOL_IMPLS),
        )
    return build_rowter(
        registry,
        profile=profile,
        repo_root=repo_root,
        default_model=default_model,
        allowed_models=allowed_models,
        chat_model_factory=chat_model_factory,
        extra_tools=extra_tools,
    )
