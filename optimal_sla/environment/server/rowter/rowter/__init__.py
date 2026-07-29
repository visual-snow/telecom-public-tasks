"""Rowter agent runtime built on rag-toolkit primitives.

Public surface:
- RowterAgent, RowterRequest, RowterResponse, build_rowter, build_telco_rowter
- Re-exports from rowter._agent for downstream consumers (UI, evals).
"""

from rowter._agent import (
    AgentEvent,
    AgentRequest,
    AgentResponse,
    ChatModelError,
    ChatTitler,
    Done,
    LocalOpenAIChatModel,
    ModelResponse,
    ModelToolCall,
    ModelUsage,
    OpenAICompatibleChatModel,
    OpenRouterChatModel,
    RowterEngine,
    ReasoningDelta,
    ReasoningSummarizer,
    RedactedReasoning,
    StreamError,
    TextDelta,
    ToolCallResult,
    ToolCallStart,
)
from rowter.agent import RowterAgent
from rowter.requests import RowterRequest, RowterResponse
from rowter.telco import build_rowter, build_telco_rowter

__all__ = [
    "AgentEvent",
    "AgentRequest",
    "AgentResponse",
    "ChatModelError",
    "ChatTitler",
    "Done",
    "LocalOpenAIChatModel",
    "ModelResponse",
    "ModelToolCall",
    "ModelUsage",
    "OpenAICompatibleChatModel",
    "OpenRouterChatModel",
    "RowterEngine",
    "ReasoningDelta",
    "ReasoningSummarizer",
    "RedactedReasoning",
    "RowterAgent",
    "RowterRequest",
    "RowterResponse",
    "StreamError",
    "TextDelta",
    "ToolCallResult",
    "ToolCallStart",
    "build_rowter",
    "build_telco_rowter",
]
