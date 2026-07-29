"""Public adapter for agent dataclasses.

Re-exports the dataclasses that downstream consumers (UI server, evals)
need without reaching into `rowter._agent`.
"""

from rowter._agent.types import (  # noqa: F401
    AgentEvent,
    AgentRequest,
    AgentResponse,
    ChatMessage,
    Done,
    ModelResponse,
    ModelToolCall,
    ReasoningDelta,
    RedactedReasoning,
    StreamError,
    TextDelta,
    ToolCallResult,
    ToolCallStart,
)

__all__ = [
    "AgentEvent",
    "AgentRequest",
    "AgentResponse",
    "ChatMessage",
    "Done",
    "ModelResponse",
    "ModelToolCall",
    "ReasoningDelta",
    "RedactedReasoning",
    "StreamError",
    "TextDelta",
    "ToolCallResult",
    "ToolCallStart",
]
