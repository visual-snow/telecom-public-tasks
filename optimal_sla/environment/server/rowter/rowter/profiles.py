from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from rowter._agent import config

from rowter.prompts import ROWTER_SYSTEM_PROMPT, build_system_prompt


@dataclass(frozen=True)
class AgentProfile:
    id: str
    prompt_id: str
    system_prompt: str
    default_model: str
    allowed_models: frozenset[str]
    reasoning_policy: dict[str, Any]
    tool_names: tuple[str, ...]
    max_tool_calls: int
    max_results: int
    max_excerpt_chars: int
    feature_flags: dict[str, Any] = field(default_factory=dict)


_CONTROL_TOOLS = ("ask_user", "save_memory")


DEFAULT_UI_PROFILE = AgentProfile(
    id="default-ui",
    prompt_id="telco-rowter-doc-qa-v1",
    system_prompt=ROWTER_SYSTEM_PROMPT,
    default_model=config.DEFAULT_CHAT_MODEL,
    allowed_models=config.ALLOWED_CHAT_MODELS,
    reasoning_policy={"effort": "medium", "exclude": False},
    tool_names=(
        "search_in_3gpp",
        "search_in_gsma",
        "search_in_oran",
        "ask_user",
        "save_memory",
    ),
    max_tool_calls=8,
    max_results=10,
    max_excerpt_chars=1200,
    feature_flags={"citation_verification": True},
)


def _plugin_tool_names(registry, opt_out: set[str] | None = None) -> tuple[str, ...]:
    opted_out = opt_out or set()
    names: list[str] = []
    seen: set[str] = set()
    for plugin in registry.list_plugins():
        for tool in plugin.manifest.tools:
            if tool.name in _CONTROL_TOOLS or tool.name in opted_out or tool.name in seen:
                continue
            seen.add(tool.name)
            names.append(tool.name)
    return tuple(names)


def build_default_ui_profile(
    registry,
    opt_out: set[str] | None = None,
    *,
    extra_tool_names: tuple[str, ...] = (),
) -> AgentProfile:
    base_names = _plugin_tool_names(registry, opt_out=opt_out) + _CONTROL_TOOLS
    seen = set(base_names)
    # Ready-wiki tool names join the profile so validate_enabled_tools does not
    # reject a toggled knowledge-base tool. Dedupe defensively.
    extras = tuple(name for name in extra_tool_names if name not in seen)
    return AgentProfile(
        id=DEFAULT_UI_PROFILE.id,
        prompt_id=DEFAULT_UI_PROFILE.prompt_id,
        system_prompt=build_system_prompt(registry, opt_out=opt_out),
        default_model=DEFAULT_UI_PROFILE.default_model,
        allowed_models=DEFAULT_UI_PROFILE.allowed_models,
        reasoning_policy=dict(DEFAULT_UI_PROFILE.reasoning_policy),
        tool_names=base_names + extras,
        max_tool_calls=DEFAULT_UI_PROFILE.max_tool_calls,
        max_results=DEFAULT_UI_PROFILE.max_results,
        max_excerpt_chars=DEFAULT_UI_PROFILE.max_excerpt_chars,
        feature_flags=dict(DEFAULT_UI_PROFILE.feature_flags),
    )


def default_ui_profile_for(
    registry,
    opt_out: set[str] | None = None,
    *,
    extra_tool_names: tuple[str, ...] = (),
) -> AgentProfile:
    return build_default_ui_profile(
        registry, opt_out=opt_out, extra_tool_names=extra_tool_names
    )


def profile_for_id(
    profile_id: str,
    *,
    base_profile: AgentProfile = DEFAULT_UI_PROFILE,
) -> AgentProfile:
    if profile_id == base_profile.id:
        return base_profile
    raise ValueError(f"unknown profile: {profile_id}")
