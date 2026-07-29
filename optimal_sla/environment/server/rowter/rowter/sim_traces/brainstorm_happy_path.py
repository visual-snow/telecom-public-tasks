"""Hermetic two-turn trace for the brainstorm happy-path UI flow.

Turn 1: model batches the clarifiers for the current scoping step into one
        ask_user call — a mix of question types (two single-select pickers and
        one multi-select). This models the model-driven 0-4 behavior; brainstorm
        no longer pins to a single question.
Turn 2: user answers in Q:/A: form; model emits a final spec fenced block.
"""

from __future__ import annotations

from rowter._agent.chat_model import (
    ModelReasoningChunk,
    ModelStreamEvent,
    ModelTextChunk,
    ModelToolCallReady,
    ModelTurnDone,
)

_ASK_CALL_ID = "brainstorm-ask-001"


EVENTS: list[ModelStreamEvent] = [
    ModelReasoningChunk(
        text=(
            "The brainstorm topic is specific, but the goal, audience, and hard "
            "constraints are all still open. I'll batch the scoping questions for "
            "this step into one ask_user call. "
        ),
        signature=None,
    ),
    ModelToolCallReady(
        id=_ASK_CALL_ID,
        name="ask_user",
        arguments={
            "questions": [
                {
                    "question": "What is the main outcome you want from the SIM-OTA tier-2 launch?",
                    "header": "Launch goal",
                    "options": [
                        {
                            "label": "Validate operator rollout readiness",
                            "description": (
                                "Focus the spec on proving the tier-2 launch path is safe to scale."
                            ),
                        },
                        {
                            "label": "Prioritize the integration backlog",
                            "description": (
                                "Focus the spec on ordering technical and partner work."
                            ),
                        },
                        {
                            "label": "Shape executive launch narrative",
                            "description": (
                                "Focus the spec on messaging, risk framing, and decision points."
                            ),
                        },
                    ],
                    "multiSelect": False,
                },
                {
                    "question": "Who is the primary audience for the spec?",
                    "header": "Audience",
                    "options": [
                        {
                            "label": "Operations and rollout engineers",
                            "description": "Readers who will run the launch and own provisioning.",
                        },
                        {
                            "label": "Program and partner managers",
                            "description": "Readers coordinating timelines and partner sign-off.",
                        },
                        {
                            "label": "Executive sponsors",
                            "description": "Readers making the go/no-go decision.",
                        },
                    ],
                    "multiSelect": False,
                },
                {
                    "question": "Which constraints must the launch respect?",
                    "header": "Constraints",
                    "options": [
                        {
                            "label": "Hard rollback within the maintenance window",
                            "description": "Provisioning must be reversible inside the agreed window.",
                        },
                        {
                            "label": "No new operator integrations",
                            "description": "Reuse existing partner integrations only.",
                        },
                        {
                            "label": "Fixed launch date",
                            "description": "The date cannot move regardless of scope.",
                        },
                    ],
                    "multiSelect": True,
                },
            ],
        },
    ),
    ModelTurnDone(finish_reason="tool_calls"),
    ModelTextChunk(
        text=(
            "```spec\n"
            "title: SIM-OTA tier-2 launch\n"
            "---\n"
            "## Context\n"
            "The tier-2 SIM-OTA launch should prove operator rollout readiness before "
            "the program scales to broader markets.\n\n"
            "## Approach\n"
            "Run a constrained launch readiness track that validates provisioning, "
            "rollback, support ownership, and partner sign-off with explicit go/no-go "
            "criteria.\n"
            "```"
        ),
    ),
    ModelTurnDone(finish_reason="stop"),
]


TOOL_RESULTS: dict[str, dict] = {}
