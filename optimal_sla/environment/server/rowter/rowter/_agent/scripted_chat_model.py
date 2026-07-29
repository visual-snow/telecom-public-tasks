"""Hermetic ScriptedChatModel for the rag-toolkit sim path.

A `ScriptedChatModel` matches the `ChatModel` protocol and replays a canned
flat list of `ModelStreamEvent`s instead of calling OpenRouter. It pairs
with a per-instance override of `VectorSearchTool.call` so the harness's
tool-call loop returns canned chunks keyed by `tool_call_id` instead of
hitting Chroma.

By default, traces live in `agent.sim_traces.<name>`. Callers that own
domain-specific runtime simulations can pass an explicit fixture package.
Each trace module must export:
    EVENTS: list[ModelStreamEvent]
        A flat sequence of chat-model events. The stream method yields
        events up to and including each `ModelTurnDone`, then returns;
        the harness's next stream() call resumes after that boundary.
        A trace with one tool call therefore needs two `ModelTurnDone`s:
        one after the tool-call ready event, one at the end of the answer.
    TOOL_RESULTS: dict[str, dict]
        Keyed by `tool_call_id` emitted in `EVENTS`. Each value is a dict
        like `{"chunks": [...]}` matching `VectorSearchResult` chunk shape.
"""

from __future__ import annotations

import importlib
import time
from collections.abc import Iterator
from typing import Any

from rowter._agent.chat_model import (
    ChatModelError,
    ModelStreamEvent,
    ModelTurnDone,
    ToolDefinition,
)
from rowter._agent.harness import RowterEngine
from rowter._agent.integrations.communication.ask_user import AskUserTool
from rowter._agent.integrations.rag import VectorSearchResult, VectorSearchTool
from rowter._agent.types import ChatMessage, ModelResponse
from toolkit.types import SearchResult

DEFAULT_FIXTURE_PACKAGE = "rowter._agent.sim_traces"
_INTER_EVENT_SLEEP_S = 0.05
_SIM_MODEL_LABEL = "sim/scripted"


class ScriptedChatModel:
    """Replays a flat `ModelStreamEvent` list, one turn per `stream()` call.

    The chat-model protocol calls `stream()` once per agent turn (the harness
    re-streams after dispatching tool calls). This class keeps a cursor into
    the fixture's flat `EVENTS` list and yields events up to and including
    the next `ModelTurnDone` on each call, so a multi-turn fixture flows
    naturally through the real harness loop.
    """

    model: str = _SIM_MODEL_LABEL

    def __init__(
        self,
        fixture_name: str,
        *,
        fixture_package: str = DEFAULT_FIXTURE_PACKAGE,
    ) -> None:
        self._fixture_name = fixture_name
        self._fixture_package = fixture_package
        self._events = _load_events(fixture_name, fixture_package=fixture_package)
        self._cursor = 0

    def complete(
        self,
        messages: list[ChatMessage],
        tools: list[ToolDefinition],
    ) -> ModelResponse:
        # Sim path is streaming-only; complete() exists to satisfy the
        # protocol but is never called by the UI streaming endpoint.
        raise ChatModelError("ScriptedChatModel does not support complete(); use stream().")

    def stream(
        self,
        messages: list[ChatMessage],
        tools: list[ToolDefinition],
    ) -> Iterator[ModelStreamEvent]:
        if self._cursor >= len(self._events):
            raise ChatModelError(
                "ScriptedChatModel fixture "
                f"'{self._fixture_package}.{self._fixture_name}' exhausted; "
                "harness asked for another turn but no events remain."
            )
        emitted = 0
        while self._cursor < len(self._events):
            event = self._events[self._cursor]
            self._cursor += 1
            if emitted > 0:
                time.sleep(_INTER_EVENT_SLEEP_S)
            yield event
            emitted += 1
            if isinstance(event, ModelTurnDone):
                return


class _NoOpStore:
    """Satisfies the `VectorStore` protocol; never actually searched.

    In sim mode the `VectorSearchTool.call` method is replaced per-instance
    to return canned results directly, so `pipeline.search` never reaches
    this store's `search()`. The methods exist only for protocol conformance.
    """

    collection_name: str = "sim-noop"
    path: str = "sim://noop"

    def add(
        self,
        ids: list[str],
        embeddings: list[list[float]],
        documents: list[str],
        metadatas: list[dict[str, Any]],
    ) -> None:
        raise NotImplementedError("Sim store is not writable.")

    def search(self, embedding: list[float], n_results: int = 5) -> list[SearchResult]:
        raise NotImplementedError(
            "Sim store.search() reached; the VectorSearchTool override "
            "should have short-circuited the call."
        )

    def count(self) -> int:
        return 0

    def list_collections(self) -> list[str]:
        return [self.collection_name]


class _NoOpEmbedder:
    """Satisfies the `Embedder` protocol; never invoked in sim mode."""

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [[0.0] for _ in texts]


def make_sim_agent(
    fixture_name: str,
    *,
    fixture_package: str = DEFAULT_FIXTURE_PACKAGE,
) -> RowterEngine:
    """Build a `RowterEngine` wired to a `ScriptedChatModel` + canned tool dispatch.

    The harness, tool definition, and event protocol are unchanged from
    the production path. Tool dispatch is short-circuited by replacing the
    sim tool's `call` method with a closure that returns canned results
    from the fixture's `TOOL_RESULTS` in insertion order. Mirrors the
    monkey-patch pattern used by `ui/frontend/tests/launch_test_backend.py`
    but scoped to a single agent instance so it doesn't leak across tests.
    """
    chat_model = ScriptedChatModel(fixture_name, fixture_package=fixture_package)
    tool_results = _load_tool_results(fixture_name, fixture_package=fixture_package)
    sim_tool = VectorSearchTool(
        name="vector_search",
        description="Sim tool: returns canned chunks from the fixture.",
        store=_NoOpStore(),
        embedder=_NoOpEmbedder(),
    )
    # AskUserTool is included so any fixture (not just ask_user_basic) can
    # emit ask_user calls — the harness short-circuits on its name.
    agent = RowterEngine(tools=[sim_tool, AskUserTool()], chat_model=chat_model)
    _install_canned_tool_dispatch(agent, tool_results)
    return agent


def _install_canned_tool_dispatch(
    agent: RowterEngine,
    tool_results: dict[str, dict[str, Any]],
) -> None:
    # `VectorSearchTool.call` does not receive the tool_call_id, so we bind
    # canned data to live calls by insertion order. Dict insertion order is
    # preserved since Python 3.7, so this is deterministic.
    canned: Iterator[VectorSearchResult] = iter(
        VectorSearchResult(
            ok=True,
            chunks=[_normalize_chunk(chunk) for chunk in payload.get("chunks", [])],
        )
        for payload in tool_results.values()
    )

    def _patched_call(
        arguments: dict[str, Any],
        max_results: int,
        max_excerpt_chars: int,
    ) -> VectorSearchResult:
        try:
            return next(canned)
        except StopIteration as exc:
            raise ChatModelError(
                "Sim fixture TOOL_RESULTS exhausted; harness dispatched "
                "more tool calls than the fixture canned."
            ) from exc

    # Replace the bound method on this specific tool instance only — no
    # `unittest.mock.patch` so there is no global state to unwind.
    sim_tool = next(iter(agent._tools_by_name.values()))
    sim_tool.call = _patched_call  # type: ignore[method-assign]


def _normalize_chunk(chunk: dict[str, Any]) -> dict[str, Any]:
    """Coerce fixture chunks into the shape `VectorSearchResult.chunks` uses.

    The harness's `_stream_chunk` reads `id`, `text_excerpt`, `similarity`,
    `metadata`, `source`, `heading` from each chunk. Fixtures may write a
    flat shape (`text`, `title`) for readability; this fills in the keys
    `_stream_chunk` actually reads.
    """
    metadata = dict(chunk.get("metadata") or {})
    source = chunk.get("source") or metadata.get("source") or chunk.get("title") or chunk["id"]
    heading = chunk.get("heading") or metadata.get("heading")
    text_excerpt = chunk.get("text_excerpt") or chunk.get("text") or ""
    similarity = chunk.get("similarity")
    if similarity is None:
        similarity = 0.5
    return {
        "id": str(chunk["id"]),
        "text_excerpt": str(text_excerpt),
        "source": str(source),
        "heading": heading,
        "similarity": float(similarity),
        "metadata": metadata,
    }


def _load_events(
    fixture_name: str,
    *,
    fixture_package: str,
) -> list[ModelStreamEvent]:
    module = _import_fixture(fixture_name, fixture_package=fixture_package)
    events = getattr(module, "EVENTS", None)
    if not isinstance(events, list) or not events:
        raise ChatModelError(
            f"Fixture '{fixture_package}.{fixture_name}' must export a non-empty EVENTS list."
        )
    return events


def _load_tool_results(
    fixture_name: str,
    *,
    fixture_package: str,
) -> dict[str, dict[str, Any]]:
    module = _import_fixture(fixture_name, fixture_package=fixture_package)
    results = getattr(module, "TOOL_RESULTS", None)
    if results is None:
        return {}
    if not isinstance(results, dict):
        raise ChatModelError(
            "Fixture "
            f"'{fixture_package}.{fixture_name}' TOOL_RESULTS must be a dict "
            "keyed by tool_call_id."
        )
    return results


def _import_fixture(fixture_name: str, *, fixture_package: str):
    module_name = f"{fixture_package}.{fixture_name}"
    try:
        return importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        missing_name = exc.name or ""
        if missing_name != module_name and not module_name.startswith(f"{missing_name}."):
            raise
        raise ChatModelError(f"Unknown sim fixture: {module_name}") from exc
