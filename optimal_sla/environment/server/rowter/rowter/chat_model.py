"""Public adapter for chat model types.

Re-exports the chat-model surface from the internal _agent package so that
external consumers (UI server, evals, sims) can depend on `rowter.chat_model`
without reaching into the private `rowter._agent` package.
"""

from rowter._agent.chat_model import (  # noqa: F401
    ChatModel,
    ChatModelError,
    ModelReasoningChunk,
    ModelRedactedReasoningChunk,
    ModelStreamEvent,
    ModelTextChunk,
    ModelToolCallReady,
    ModelTurnDone,
    ModelUsage,
    OpenAICompatibleChatModel,
    OpenRouterChatModel,
    ToolDefinition,
)

__all__ = [
    "ChatModel",
    "ChatModelError",
    "ModelReasoningChunk",
    "ModelRedactedReasoningChunk",
    "ModelStreamEvent",
    "ModelTextChunk",
    "ModelToolCallReady",
    "ModelTurnDone",
    "ModelUsage",
    "OpenAICompatibleChatModel",
    "OpenRouterChatModel",
    "ToolDefinition",
]
