"""Hermetic two-turn trace for the SaveMemory UI flow.

Turn 1: model emits a brief acknowledgement reasoning, then calls
        save_memory with one bullet. The harness short-circuits — no
        tool_result is produced.
Turn 2: a synthetic next user message "[memory:saved=1,discarded=0]"
        arrives. The model acknowledges and closes the turn.

The ScriptedChatModel cursor advances past each `ModelTurnDone`, so the
harness re-streams cleanly between turns. No TOOL_RESULTS entries are
needed because save_memory never reaches `.call()`.
"""

from __future__ import annotations

from rowter._agent.chat_model import (
    ModelReasoningChunk,
    ModelStreamEvent,
    ModelTextChunk,
    ModelToolCallReady,
    ModelTurnDone,
)

_SAVE_CALL_ID = "save-001"


EVENTS: list[ModelStreamEvent] = [
    ModelReasoningChunk(
        text="The user asked me to remember a stable fact. ",
        signature=None,
    ),
    ModelReasoningChunk(
        text="I'll propose it via save_memory and wait for confirmation.",
        signature="sig-save-1",
    ),
    ModelToolCallReady(
        id=_SAVE_CALL_ID,
        name="save_memory",
        arguments={"items": [{"content": "Works on the 5GC AMF."}]},
    ),
    ModelTurnDone(finish_reason="tool_calls"),
    ModelTextChunk(
        text="Got it — saved that you work on the 5GC AMF.",
    ),
    ModelTurnDone(finish_reason="stop"),
]


TOOL_RESULTS: dict[str, dict] = {}
