"""SaveMemory tool — yields control to the UI to confirm memory writes.

Mirrors the AskUser pattern. The .call() method is never invoked; the
agent harness short-circuits on this tool name (see rowter._agent.harness)
because the confirmation comes back as the next user message, not as a
tool_result in the same turn.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from rowter._agent.chat_model import ToolDefinition

if TYPE_CHECKING:
    from rowter._agent.integrations._registry import RuntimeContext
    from rowter.tools import ToolSpec

SAVE_MEMORY_TOOL_NAME = "save_memory"

_DESCRIPTION = (
    "Propose memories to save about the user. Each item is one fact; the "
    "user reviews and accepts, edits, or dismisses each one. To correct "
    "an existing memory, set `replaces` to the text being corrected "
    "(rather than adding a duplicate) and put the corrected fact in "
    "`content`. Calling this ends your turn; it resumes after the user "
    "decides."
)


@dataclass(frozen=True)
class SaveMemoryTool:
    name: str = SAVE_MEMORY_TOOL_NAME
    description: str = _DESCRIPTION

    def definition(self, max_results: int = 5) -> ToolDefinition:
        return ToolDefinition(
            name=self.name,
            description=self.description,
            parameters={
                "type": "object",
                "additionalProperties": False,
                "required": ["items"],
                "properties": {
                    "items": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": 5,
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["content"],
                            "properties": {
                                "content": {
                                    "type": "string",
                                    "minLength": 1,
                                    "maxLength": 500,
                                    "description": "One fact about the user.",
                                },
                                "replaces": {
                                    "type": "string",
                                    "minLength": 1,
                                    "maxLength": 500,
                                    "description": (
                                        "The existing memory text this corrects. Omit when "
                                        "adding a new memory."
                                    ),
                                },
                            },
                        },
                    },
                },
            },
        )

    def call(
        self,
        arguments: dict[str, Any],
        max_results: int,
        max_excerpt_chars: int,
    ) -> Any:
        raise RuntimeError(
            "SaveMemoryTool.call() must never be invoked — the harness short-circuits "
            f"on tool name {SAVE_MEMORY_TOOL_NAME!r} before reaching .call()."
        )


def build_save_memory_tool(spec: ToolSpec, ctx: RuntimeContext) -> SaveMemoryTool:
    return SaveMemoryTool()
