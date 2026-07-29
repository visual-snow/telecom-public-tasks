"""Neutral document-search trace for the generic ScriptedChatModel default."""

from __future__ import annotations

from rowter._agent.chat_model import (
    ModelReasoningChunk,
    ModelStreamEvent,
    ModelTextChunk,
    ModelToolCallReady,
    ModelTurnDone,
)

_TOOL_CALL_ID = "generic-search-1"


EVENTS: list[ModelStreamEvent] = [
    ModelReasoningChunk(
        text="The user is asking for a document-grounded answer. ",
        signature=None,
    ),
    ModelReasoningChunk(
        text="I should search the indexed documents before responding.",
        signature="sig-generic-1",
    ),
    ModelToolCallReady(
        id=_TOOL_CALL_ID,
        name="vector_search",
        arguments={"query": "document search overview", "scope": "focused"},
    ),
    ModelTurnDone(finish_reason="tool_calls"),
    ModelReasoningChunk(
        text="The retrieved chunks cover the main points and provide citations. ",
        signature=None,
    ),
    ModelTextChunk(
        text="The documents describe a search workflow that retrieves relevant ",
    ),
    ModelTextChunk(
        text="chunks, summarizes the answer, and cites the supporting passages ",
    ),
    ModelTextChunk(text="[1] [2]."),
    ModelTurnDone(finish_reason="stop"),
]


TOOL_RESULTS: dict[str, dict] = {
    _TOOL_CALL_ID: {
        "chunks": [
            {
                "id": "doc-1",
                "title": "Search Workflow",
                "source": "Search Workflow",
                "heading": "Retrieval",
                "text": (
                    "A document-search workflow embeds the user question, finds "
                    "nearby indexed passages, and returns the most relevant chunks."
                ),
                "similarity": 0.86,
                "metadata": {"slug": "search-workflow"},
            },
            {
                "id": "doc-2",
                "title": "Answer Synthesis",
                "source": "Answer Synthesis",
                "heading": "Citations",
                "text": (
                    "The answer step summarizes retrieved evidence and cites the "
                    "chunks that support the final response."
                ),
                "similarity": 0.79,
                "metadata": {"slug": "answer-synthesis"},
            },
        ],
    },
}
