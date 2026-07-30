"""Shared tool contracts: definition schema, usage accounting, Tool Protocol.

Moved from rowter._agent (chat_model.ToolDefinition, types.ModelUsage,
tools.Tool) so retrieval tools and the MCP server can use them without
importing the agent core. rowter re-exports these under the old paths.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, NamedTuple, Protocol, runtime_checkable


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    parameters: dict[str, Any]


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


@runtime_checkable
class Tool(Protocol):
    name: str
    description: str

    def definition(self, max_results: int = 5) -> ToolDefinition: ...

    def call(
        self,
        arguments: dict[str, Any],
        max_results: int,
        max_excerpt_chars: int,
    ) -> Any: ...
