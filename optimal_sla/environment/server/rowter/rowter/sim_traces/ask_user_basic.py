"""Hermetic two-turn trace for the AskUser UI flow.

Turn 1: model reasons briefly, then calls ask_user with two clarifying questions.
        The harness short-circuits — no tool_result is produced.
Turn 2: user message arrives in Q:/A: form. Model synthesizes a final answer.

The ScriptedChatModel cursor advances past each `ModelTurnDone`, so the harness
re-streams cleanly between turns. No TOOL_RESULTS entries are needed because
ask_user never reaches `.call()`.
"""

from __future__ import annotations

from rowter._agent.chat_model import (
    ModelReasoningChunk,
    ModelStreamEvent,
    ModelTextChunk,
    ModelToolCallReady,
    ModelTurnDone,
)

_ASK_CALL_ID = "ask-001"


EVENTS: list[ModelStreamEvent] = [
    # Turn 1 — brief reasoning then ask_user.
    ModelReasoningChunk(
        text="The user's question is ambiguous about which routing they mean. ",
        signature=None,
    ),
    ModelReasoningChunk(
        text="I'll ask before searching.",
        signature="sig-ask-1",
    ),
    ModelToolCallReady(
        id=_ASK_CALL_ID,
        name="ask_user",
        arguments={
            "questions": [
                {
                    "question": "Which kind of routing did you mean?",
                    "header": "Routing type",
                    "options": [
                        {
                            "label": "Network routing (BGP / OSPF)",
                            "description": "Carrier, enterprise, or IP packet routing.",
                        },
                        {
                            "label": "Application routing (Next.js, React Rowter)",
                            "description": "Frontend or backend app route handling.",
                        },
                        {
                            "label": "Message routing (Kafka, RabbitMQ)",
                            "description": "Queue, stream, or broker message delivery.",
                        },
                    ],
                    "multiSelect": False,
                },
                {
                    "question": "Which platform or device family?",
                    "header": "Platform",
                    "options": [
                        {"label": "Cisco IOS", "description": "Cisco rowter or switch software."},
                        {"label": "Juniper Junos", "description": "Juniper network operating system."},
                        {"label": "Arista EOS", "description": "Arista switch operating system."},
                    ],
                    "multiSelect": False,
                },
            ],
        },
    ),
    ModelTurnDone(finish_reason="tool_calls"),
    # Turn 2 — synthesize a final answer from the Q:/A: user message.
    ModelTextChunk(
        text=(
            "For BGP route flap on Cisco IOS, the most common cause is route "
            "policy oscillation between upstream peers."
        ),
    ),
    ModelTurnDone(finish_reason="stop"),
]


TOOL_RESULTS: dict[str, dict] = {}
