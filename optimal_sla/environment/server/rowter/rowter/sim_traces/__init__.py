"""Rowter-owned runtime sim traces.

Each module here exports:
    EVENTS: list[ModelStreamEvent]
        Flat sequence of chat-model events. `ScriptedChatModel.stream()`
        yields events up to and including each `ModelTurnDone`, then
        returns so the harness can dispatch tools before re-streaming.
    TOOL_RESULTS: dict[str, dict]
        Keyed by `tool_call_id` from the EVENTS list. Each value is a
        dict like `{"chunks": [...]}` matching `VectorSearchResult`
        chunk shape. Consumed in insertion order by `make_sim_agent`'s
        override of `VectorSearchTool.call`.
"""
