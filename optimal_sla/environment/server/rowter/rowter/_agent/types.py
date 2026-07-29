"""Shared data types for the RAG agent."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, NamedTuple

ChatMessage = dict[str, Any]
AgentStatus = Literal["answered", "error", "awaiting_user"]


@dataclass(frozen=True)
class AgentRequest:
    messages: list[ChatMessage]
    max_tool_calls: int = 6
    max_results: int = 5
    max_excerpt_chars: int = 1200
    enabled_tools: set[str] | None = None


@dataclass(frozen=True)
class ModelToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


class ModelUsage(NamedTuple):
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    reasoning_tokens: int | None = None
    cached_tokens: int | None = None
    cache_write_tokens: int | None = None
    cost: float | None = None
    peak_prompt_tokens: int | None = None
    embedding_tokens: int | None = None
    embedding_cost: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {key: value for key, value in self._asdict().items() if value is not None}


def add_model_usage(
    current: ModelUsage | None,
    usage: ModelUsage | None,
    *,
    include_peak: bool = True,
) -> ModelUsage | None:
    if usage is None:
        return current
    if current is None:
        if include_peak:
            return usage
        return usage._replace(peak_prompt_tokens=None)

    def _sum_int(name: str) -> int | None:
        left = getattr(current, name)
        right = getattr(usage, name)
        if left is None and right is None:
            return None
        return (left or 0) + (right or 0)

    def _sum_float(name: str) -> float | None:
        left = getattr(current, name)
        right = getattr(usage, name)
        if left is None and right is None:
            return None
        return (left or 0.0) + (right or 0.0)

    cost = _sum_float("cost")

    peaks = [
        value
        for value in (
            current.peak_prompt_tokens,
            usage.peak_prompt_tokens if include_peak else None,
        )
        if value is not None
    ]
    return ModelUsage(
        prompt_tokens=_sum_int("prompt_tokens"),
        completion_tokens=_sum_int("completion_tokens"),
        total_tokens=_sum_int("total_tokens"),
        reasoning_tokens=_sum_int("reasoning_tokens"),
        cached_tokens=_sum_int("cached_tokens"),
        cache_write_tokens=_sum_int("cache_write_tokens"),
        cost=cost,
        peak_prompt_tokens=max(peaks) if peaks else None,
        embedding_tokens=_sum_int("embedding_tokens"),
        embedding_cost=_sum_float("embedding_cost"),
    )


@dataclass(frozen=True)
class ModelResponse:
    content: str = ""
    tool_calls: list[ModelToolCall] = field(default_factory=list)
    finish_reason: str | None = None
    usage: ModelUsage | None = None


@dataclass(frozen=True)
class AgentResponse:
    status: AgentStatus
    answer: str
    citations: list[dict[str, Any]]
    tool_calls: list[dict[str, Any]]
    grounded: bool = True
    usage: ModelUsage | None = None


@dataclass(frozen=True)
class ToolCallStart:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ToolCallResult:
    id: str
    ok: bool
    chunks: list[dict[str, Any]] | None
    error: str | None


@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass(frozen=True)
class ReasoningDelta:
    text: str
    signature: str | None = None


@dataclass(frozen=True)
class RedactedReasoning:
    data: str


@dataclass(frozen=True)
class AskUserRequested:
    id: str
    questions: list[dict[str, Any]]


@dataclass(frozen=True)
class SaveMemoryRequested:
    id: str
    items: list[dict[str, Any]]


@dataclass(frozen=True)
class Done:
    status: AgentStatus
    citations: list[dict[str, Any]]
    answer: str
    tool_calls: list[dict[str, Any]]
    grounded: bool = True
    usage: ModelUsage | None = None


@dataclass(frozen=True)
class StreamError:
    message: str
    code: str | None = None


AgentEvent = (
    ToolCallStart
    | ToolCallResult
    | TextDelta
    | ReasoningDelta
    | RedactedReasoning
    | AskUserRequested
    | SaveMemoryRequested
    | Done
    | StreamError
)
