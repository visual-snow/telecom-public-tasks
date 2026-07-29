"""Tool Protocol — the agent core's only contract for callable tools.

Concrete tools (vector search, web search, file reads, etc.) live in
`agent/integrations/`. The harness type-annotates `tools: list[Tool]`
so any module that defines `name`, `description`, `definition()`, and
`call()` can be passed in.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from rowter._agent.chat_model import ToolDefinition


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
