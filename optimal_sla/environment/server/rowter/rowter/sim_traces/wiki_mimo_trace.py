"""Canned 'LTE MIMO antennas' trace used by the reasoning-restore sim path.

Mirrors the wire trace from the approved mockup at
`.superpowers/brainstorm/46986-1778769456/content/wiki-mimo-animated.html`.

The events list is flat; the two `ModelTurnDone` markers separate the
reasoning-before-tool turn from the reasoning-after-tool answer turn. The
`ScriptedChatModel` cursor uses those markers to bound each `stream()` call.

Tool results are keyed by the `tool_call_id` emitted in `EVENTS`. They are
consumed by `make_sim_agent` in insertion order via a per-instance override
of `VectorSearchTool.call`.
"""

from __future__ import annotations

from rowter._agent.chat_model import (
    ModelReasoningChunk,
    ModelStreamEvent,
    ModelTextChunk,
    ModelToolCallReady,
    ModelTurnDone,
)

_TOOL_CALL_ID = "t1"


EVENTS: list[ModelStreamEvent] = [
    # Turn 1 — reasoning then a single vector_search call.
    ModelReasoningChunk(text="The user is asking about LTE antennas. ", signature=None),
    ModelReasoningChunk(
        text="I should check the wiki before answering — ",
        signature=None,
    ),
    ModelReasoningChunk(text="MIMO is the key thing here.", signature="sig-1a2b"),
    ModelToolCallReady(
        id=_TOOL_CALL_ID,
        name="vector_search",
        arguments={"query": "LTE MIMO antennas", "scope": "focused"},
    ),
    ModelTurnDone(finish_reason="tool_calls"),
    # Turn 2 — reasoning about the retrieved chunks, then the cited answer.
    ModelReasoningChunk(
        text="The wiki confirms 2x2 spatial multiplexing is the canonical LTE config. ",
        signature=None,
    ),
    ModelReasoningChunk(text="I'll cite both chunks in the answer.", signature="sig-3c4d"),
    ModelTextChunk(
        text=(
            "LTE antennas use **MIMO** (Multiple-Input Multiple-Output) "
            "to spatially multiplex "
        ),
    ),
    ModelTextChunk(
        text="data streams across multiple antennas, exploiting independent fading paths ",
    ),
    ModelTextChunk(
        text="between transmitter and receiver [1]. The baseline LTE downlink is 2x2, ",
    ),
    ModelTextChunk(text="with 4x4 reserved for higher UE categories [2]."),
    ModelTurnDone(finish_reason="stop"),
]


TOOL_RESULTS: dict[str, dict] = {
    _TOOL_CALL_ID: {
        "chunks": [
            {
                "id": "c1",
                "title": "MIMO (Wireless Communication)",
                "source": "MIMO (Wireless Communication)",
                "heading": "Spatial multiplexing in LTE",
                "text": (
                    "MIMO (Multiple-Input Multiple-Output) uses multiple antennas at "
                    "both transmitter and receiver to exploit multipath propagation. "
                    "In LTE, spatial multiplexing splits the data stream across "
                    "independent fading paths, increasing throughput without "
                    "additional bandwidth. The canonical LTE downlink configuration "
                    "is 2x2 MIMO."
                ),
                "similarity": 0.91,
                "metadata": {"slug": "mimo-wireless-communication"},
            },
            {
                "id": "c2",
                "title": "LTE Air Interface",
                "source": "LTE Air Interface",
                "heading": "Antenna configurations",
                "text": (
                    "The LTE air interface specifies antenna configurations from "
                    "1x2 SIMO up to 4x4 MIMO. UE category determines the maximum "
                    "supported configuration: categories 1-3 cap at 2x2, while "
                    "category 4 and above support 4x4 downlink MIMO."
                ),
                "similarity": 0.84,
                "metadata": {"slug": "lte-air-interface"},
            },
        ],
    },
}


# Stable aliases for test-eng (T9) — both per-fixture names and the
# generic `EVENTS` / `TOOL_RESULTS` names are part of the public contract.
WIKI_MIMO_EVENTS = EVENTS
WIKI_MIMO_TOOL_RESULTS = TOOL_RESULTS
