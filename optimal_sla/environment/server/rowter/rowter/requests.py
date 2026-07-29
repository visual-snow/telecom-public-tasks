from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from rowter.profiles import AgentProfile

RowterStatus = Literal["answered", "error", "awaiting_user"]


@dataclass(frozen=True)
class RowterRequest:
    messages: list[dict[str, Any]]
    model: str | None = None
    # A profile id resolved against the runtime, or a caller-supplied
    # AgentProfile instance used as-is (eval harnesses build their own).
    profile: str | AgentProfile = "default-ui"
    enabled_tools: set[str] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    # Extra guidance APPENDED to the profile's system prompt for this turn; the
    # base prompt stays in force. Brainstorm mode rides on this: chat appends its
    # brainstorm guidance so the agent keeps all its normal abilities (incl.
    # doc-QA search) and ALSO clarifies + emits a spec. None outside brainstorm.
    system_prompt_extension: str | None = None


@dataclass(frozen=True)
class RowterResponse:
    status: RowterStatus
    answer: str
    citations: list[dict[str, Any]]
    tool_calls: list[dict[str, Any]]
    grounded: bool
    trace: Any | None = None
    usage: dict[str, Any] | None = None
