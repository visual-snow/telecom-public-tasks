"""AskUser tool — yields control to the UI for clarifying questions.

The .call() method here is never invoked. The agent harness short-circuits
on this tool name (see rowter._agent.harness) because the answers come back
as the next user message, not as a tool_result in the same turn.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from rowter._agent.chat_model import ToolDefinition

if TYPE_CHECKING:
    from rowter._agent.integrations._registry import RuntimeContext
    from rowter.tools import ToolSpec

ASK_USER_TOOL_NAME = "ask_user"

_DESCRIPTION = (
    "Ask the user 1-4 short clarifying questions when ambiguity blocks a "
    "good answer. Choose how many to send and each question's shape "
    "(open-ended, single-select, or multi-select) to fit what's actually "
    "unclear; do not default to exactly one. For factual retrieval "
    "ambiguity, use this only after at "
    "least one search. For user preferences, requirements, target audience, "
    "or other non-retrieval ambiguity, pre-search clarification is allowed. "
    "Do not narrate the ask. Do not use for confirmation ('do you want me "
    "to...') — only for genuine ambiguity in what the user wants. The "
    "model's turn ends the moment this is called; answers arrive as the "
    "next user message. Users can always provide Other/free-form answers."
)


@dataclass(frozen=True)
class AskUserTool:
    name: str = ASK_USER_TOOL_NAME
    description: str = _DESCRIPTION

    def definition(self, max_results: int = 5) -> ToolDefinition:
        option_item_schema = {
            "type": "object",
            "additionalProperties": False,
            "required": ["label"],
            "properties": {
                "label": {"type": "string"},
                "description": {"type": "string"},
                "preview": {"type": "string"},
            },
        }

        # Either zero options (open-form question) or 2-4 options (picker).
        # A single-option ask is forbidden — it offers no real choice.
        options_schema = {
            "type": "array",
            "maxItems": 4,
            "anyOf": [{"maxItems": 0}, {"minItems": 2}],
            "items": option_item_schema,
        }

        question_item_schema = {
            "type": "object",
            "additionalProperties": False,
            "required": ["question", "header", "options", "multiSelect"],
            "properties": {
                "question": {"type": "string"},
                "header": {"type": "string"},
                "options": options_schema,
                "multiSelect": {"type": "boolean"},
            },
        }

        return ToolDefinition(
            name=self.name,
            description=self.description,
            parameters={
                "type": "object",
                "additionalProperties": False,
                "required": ["questions"],
                "properties": {
                    "questions": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": 4,
                        "items": question_item_schema,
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
            "AskUserTool.call() must never be invoked — the harness short-circuits "
            f"on tool name {ASK_USER_TOOL_NAME!r} before reaching .call()."
        )


def build_ask_user_tool(spec: ToolSpec, ctx: RuntimeContext) -> AskUserTool:
    return AskUserTool()
