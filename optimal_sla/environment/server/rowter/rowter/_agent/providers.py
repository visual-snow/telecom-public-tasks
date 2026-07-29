"""Built-in LLM provider presets for the chat model.

Stdlib-only, no import-time env reads. Each preset is an OpenAI-compatible
endpoint reachable with a Bearer API key. `custom` (a user-supplied base URL)
is represented by the absence of a preset, not an entry here.

Vendor-agnostic by design (Rowter targets cheap coding-plan subscriptions, not
Anthropic Claude). The `supports_or_reasoning` flag controls whether the
OpenRouter-specific `reasoning` payload extension is sent — true only for
OpenRouter, whose gateway understands it.
"""

from __future__ import annotations

from dataclasses import dataclass

CUSTOM_PROVIDER_ID = "custom"


@dataclass(frozen=True)
class Provider:
    id: str
    label: str
    base_url: str
    recommended_models: tuple[str, ...]
    key_required: bool
    supports_or_reasoning: bool
    keys_url: str = ""  # where the user gets a key (UI hint; optional)


# NOTE: base_url / recommended_models below are best-known at authoring time.
# Verify each against current provider docs before merging (a quick web check).
PRESETS: tuple[Provider, ...] = (
    Provider(
        id="openrouter",
        label="OpenRouter",
        base_url="https://openrouter.ai/api/v1",
        recommended_models=("deepseek/deepseek-v4-pro",),
        key_required=True,
        supports_or_reasoning=True,
        keys_url="https://openrouter.ai/keys",
    ),
    Provider(
        id="deepseek",
        label="DeepSeek",
        base_url="https://api.deepseek.com/v1",
        recommended_models=("deepseek-chat", "deepseek-reasoner"),
        key_required=True,
        supports_or_reasoning=False,
        keys_url="https://platform.deepseek.com/api_keys",
    ),
    Provider(
        id="zhipu-glm",
        label="Zhipu GLM",
        base_url="https://api.z.ai/api/paas/v4",
        recommended_models=("glm-4.6", "glm-4.5-air"),
        key_required=True,
        supports_or_reasoning=False,
        keys_url="https://z.ai/manage-apikey/apikey-list",
    ),
    Provider(
        id="moonshot",
        label="Moonshot Kimi",
        base_url="https://api.moonshot.ai/v1",
        recommended_models=("kimi-k2-0905-preview",),
        key_required=True,
        supports_or_reasoning=False,
        keys_url="https://platform.moonshot.ai/console/api-keys",
    ),
    Provider(
        id="qwen",
        label="Qwen",
        base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        recommended_models=("qwen3-coder-plus", "qwen-plus"),
        key_required=True,
        supports_or_reasoning=False,
        keys_url="https://bailian.console.alibabacloud.com/",
    ),
    Provider(
        id="openai",
        label="OpenAI",
        base_url="https://api.openai.com/v1",
        recommended_models=("gpt-4.1", "gpt-4.1-mini"),
        key_required=True,
        supports_or_reasoning=False,
        keys_url="https://platform.openai.com/api-keys",
    ),
)

_BY_ID: dict[str, Provider] = {p.id: p for p in PRESETS}


def get_provider(provider_id: str) -> Provider | None:
    """Return the preset for `provider_id`, or None for `custom`/unknown ids."""
    return _BY_ID.get(provider_id)
