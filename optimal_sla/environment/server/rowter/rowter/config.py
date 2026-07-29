"""Public adapter for agent config.

Re-exports model registry, allowlist, and default model selection so that
external consumers (UI server, evals) can depend on `rowter.config` rather
than reaching into `rowter._agent`.
"""

from rowter._agent.config import (  # noqa: F401
    AGENT_MAX_RESULTS,
    AGENT_MAX_RESULTS_UI,
    AGENT_MAX_TOOL_CALLS,
    AGENT_MAX_TOOL_CALLS_UI,
    ALLOWED_CHAT_MODELS,
    DEFAULT_CHAT_MODEL,
    DEFAULT_CONTEXT_WINDOW,
    MODEL_CONTEXT_WINDOWS,
)

__all__ = [
    "AGENT_MAX_RESULTS",
    "AGENT_MAX_RESULTS_UI",
    "AGENT_MAX_TOOL_CALLS",
    "AGENT_MAX_TOOL_CALLS_UI",
    "ALLOWED_CHAT_MODELS",
    "DEFAULT_CHAT_MODEL",
    "DEFAULT_CONTEXT_WINDOW",
    "MODEL_CONTEXT_WINDOWS",
]
