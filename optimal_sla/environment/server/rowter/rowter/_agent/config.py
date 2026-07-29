"""Single source of truth for agent defaults: chat model, loop knobs,
OpenRouter chat wiring, titler/summarizer caps, env-var names.

Stdlib-only by design — no concrete backends imported here.

Read this file first if you are trying to understand the agent. Touch
a constant here, not the call sites.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Chat model defaults
# ---------------------------------------------------------------------------
DEFAULT_CHAT_MODEL: str = "deepseek/deepseek-v4-pro"
REASONING_CAPABLE_MODELS: frozenset[str] = frozenset({
    "deepseek/deepseek-v4-pro",
})
ALLOWED_CHAT_MODELS: frozenset[str] = frozenset({
    "deepseek/deepseek-v4-pro",
})
MODEL_CONTEXT_WINDOWS: dict[str, int] = {
    "deepseek/deepseek-v4-pro": 1_000_000,
}
# Fallback window for user-configured models we have no exact figure for.
DEFAULT_CONTEXT_WINDOW: int = 128_000

# ---------------------------------------------------------------------------
# OpenRouter chat wiring
# ---------------------------------------------------------------------------
OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
OPENROUTER_CHAT_URL: str = "https://openrouter.ai/api/v1/chat/completions"
CHAT_TIMEOUT_S: float = 120.0
LOCAL_OPENAI_BASE_URL: str = "http://127.0.0.1:8080/v1"
DEFAULT_LOCAL_CHAT_MODEL: str = "gemma-4-e4b-it"

# ---------------------------------------------------------------------------
# Env-var names — strings only. Each runtime lookup stays at its call site
# so no env vars are read at import time.
# ---------------------------------------------------------------------------
ENV_OPENROUTER_API_KEY: str = "OPENROUTER_API_KEY"
ENV_OPENROUTER_CHAT_MODEL: str = "OPENROUTER_CHAT_MODEL"

# ---------------------------------------------------------------------------
# Agent loop knobs
# ---------------------------------------------------------------------------
AGENT_MAX_TOOL_CALLS: int = 6
AGENT_MAX_TOOL_CALLS_UI: int = 8
AGENT_MAX_RESULTS: int = 5
AGENT_MAX_RESULTS_UI: int = 10
AGENT_MAX_EXCERPT_CHARS: int = 1200

# Scope label → n_results cap for the vector_search tool.
# Model picks a label; numbers anchor as a side effect of the description.
SCOPE_TO_N: dict[str, int] = {"narrow": 2, "focused": 5, "broad": 10}

# ---------------------------------------------------------------------------
# Titler / summarizer caps
# ---------------------------------------------------------------------------
TITLE_WORD_CAP: int = 8
SUMMARY_WORD_CAP: int = 15
