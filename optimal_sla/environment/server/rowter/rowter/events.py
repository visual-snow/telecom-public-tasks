from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal


@dataclass(frozen=True)
class RowterEventBase:
    run_id: str
    ordinal: int
    timestamp_ms: int


@dataclass(frozen=True)
class RunStarted(RowterEventBase):
    type: Literal["run_started"] = "run_started"
    profile: str = ""
    prompt_id: str = ""
    model: str = ""
    enabled_tools: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ModelTurnStarted(RowterEventBase):
    type: Literal["model_turn_started"] = "model_turn_started"


@dataclass(frozen=True)
class ReasoningDelta(RowterEventBase):
    text: str = ""
    signature: str | None = None
    type: Literal["reasoning_delta"] = "reasoning_delta"


@dataclass(frozen=True)
class RedactedReasoning(RowterEventBase):
    data: str = ""
    type: Literal["redacted_reasoning"] = "redacted_reasoning"


@dataclass(frozen=True)
class ToolCallStarted(RowterEventBase):
    id: str = ""
    name: str = ""
    arguments: dict[str, Any] = field(default_factory=dict)
    type: Literal["tool_call_started"] = "tool_call_started"


@dataclass(frozen=True)
class ToolCallCompleted(RowterEventBase):
    id: str = ""
    ok: bool = False
    chunks: list[dict[str, Any]] | None = None
    error: str | None = None
    type: Literal["tool_call_completed"] = "tool_call_completed"


@dataclass(frozen=True)
class AskUserRequested(RowterEventBase):
    id: str = ""
    questions: list[dict[str, Any]] = field(default_factory=list)
    type: Literal["ask_user_requested"] = "ask_user_requested"


@dataclass(frozen=True)
class SaveMemoryRequested(RowterEventBase):
    id: str = ""
    items: list[dict[str, Any]] = field(default_factory=list)
    type: Literal["save_memory_requested"] = "save_memory_requested"


@dataclass(frozen=True)
class TextDelta(RowterEventBase):
    text: str = ""
    type: Literal["text_delta"] = "text_delta"


@dataclass(frozen=True)
class CitationVerificationCompleted(RowterEventBase):
    citations: list[dict[str, Any]] = field(default_factory=list)
    grounded: bool = True
    type: Literal["citation_verification_completed"] = "citation_verification_completed"


@dataclass(frozen=True)
class RunCompleted(RowterEventBase):
    status: str = "answered"
    answer: str = ""
    grounded: bool = True
    usage: dict[str, Any] | None = None
    type: Literal["run_completed"] = "run_completed"


@dataclass(frozen=True)
class RunErrored(RowterEventBase):
    message: str = ""
    code: str | None = None
    type: Literal["run_errored"] = "run_errored"


@dataclass(frozen=True)
class TraceFinalized(RowterEventBase):
    trace: Any = None
    type: Literal["trace_finalized"] = "trace_finalized"


RowterEvent = (
    RunStarted
    | ModelTurnStarted
    | ReasoningDelta
    | RedactedReasoning
    | ToolCallStarted
    | ToolCallCompleted
    | TextDelta
    | CitationVerificationCompleted
    | AskUserRequested
    | SaveMemoryRequested
    | RunCompleted
    | RunErrored
    | TraceFinalized
)
