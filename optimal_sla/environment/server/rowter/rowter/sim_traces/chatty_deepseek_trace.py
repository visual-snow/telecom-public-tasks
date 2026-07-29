"""Chatty reasoning trace mimicking DeepSeek V4 Pro with tools.

DeepSeek V4 Pro interleaves *text commentary* with tool calls inside a
single turn: it streams a planning sentence, then a tool call, gets the
result, streams another planning sentence, calls again, and so on. The
canonical telco-wiki/wiki_mimo_trace fixture does NOT exercise that shape
(it follows reasoning -> tool -> reasoning -> answer), which is why the
frontend `buildRenderBlocks` `textStarted` gate silently dropped subsequent
tool-invocation parts in production.

Four turns, structured to surface the bug:

  Turn 1: reasoning + preamble text + tool_call(search 1)  -> finish=tool_calls
  Turn 2: text commentary + tool_call(search 2)            -> finish=tool_calls
  Turn 3: empty text-only stop                             -> finish=stop
  Turn 4: fallback final cited answer (tools disabled)     -> finish=stop
"""

from __future__ import annotations

from rowter._agent.chat_model import (
    ModelReasoningChunk,
    ModelStreamEvent,
    ModelTextChunk,
    ModelToolCallReady,
    ModelTurnDone,
)

_TOOL_CALL_ID_1 = "chatty-1"
_TOOL_CALL_ID_2 = "chatty-2"


EVENTS: list[ModelStreamEvent] = [
    # Turn 1 — reasoning, preamble TEXT, then a tool call.
    # The preamble text is what trips `textStarted=true` in the buggy
    # frontend renderer; once it lands, every later tool-invocation part is
    # dropped from the trace bubble.
    ModelReasoningChunk(
        text="The user wants fun facts. I'll search the GSMA corpus.",
        signature=None,
    ),
    ModelTextChunk(text="Let me search for some fun GSMA facts. "),
    ModelToolCallReady(
        id=_TOOL_CALL_ID_1,
        name="vector_search",
        arguments={"query": "fun GSMA facts", "scope": "broad"},
    ),
    ModelTurnDone(finish_reason="tool_calls"),
    # Turn 2 — more commentary text, then a second tool call.
    ModelTextChunk(text="That first search was a bit dry. Let me try again. "),
    ModelToolCallReady(
        id=_TOOL_CALL_ID_2,
        name="vector_search",
        arguments={"query": "GSMA history quirky facts", "scope": "broad"},
    ),
    ModelTurnDone(finish_reason="tool_calls"),
    # Turn 3 — model fails to synthesize after the final tool call.
    ModelTurnDone(finish_reason="stop"),
    # Turn 4 — fallback no-tools synthesis.
    ModelTextChunk(
        text="Here are two fun GSMA facts: the association traces back to 1995 ",
    ),
    ModelTextChunk(
        text="[1], and the GSM logo predates the modern association "
        "by several years [2].",
    ),
    ModelTurnDone(finish_reason="stop"),
]


TOOL_RESULTS: dict[str, dict] = {
    _TOOL_CALL_ID_1: {
        "chunks": [
            {
                "id": "c1",
                "title": "GSMA History",
                "source": "GSMA History",
                "heading": "Founding",
                "text": (
                    "The GSM Association was founded in 1995 to represent the "
                    "interests of mobile network operators worldwide."
                ),
                "similarity": 0.88,
                "metadata": {"slug": "gsma-history"},
            },
        ],
    },
    _TOOL_CALL_ID_2: {
        "chunks": [
            {
                "id": "c2",
                "title": "GSM Brand Marks",
                "source": "GSM Brand Marks",
                "heading": "Logo lineage",
                "text": (
                    "The GSM logo and mark predate the modern GSM Association, "
                    "originating with the Groupe Speciale Mobile working group."
                ),
                "similarity": 0.81,
                "metadata": {"slug": "gsm-brand-marks"},
            },
        ],
    },
}


CHATTY_DEEPSEEK_EVENTS = EVENTS
CHATTY_DEEPSEEK_TOOL_RESULTS = TOOL_RESULTS
