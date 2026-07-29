"""Core native tool-calling RAG agent loop."""

from __future__ import annotations

import json
import re
import sys
import traceback
from collections.abc import Iterator
from typing import Any

# Mirrors the frontend regexes in ui/frontend/src/lib/citations/rewrite.tsx.
# Legacy marker shape: `[chunk_<n>](<full chunk id>)`. Kept during the
# migration so older model outputs and fixtures still verify. Captured group
# 1 is the chunk id used downstream.
_LEGACY_CITATION_MARKER_RE = re.compile(r"\[chunk_\d+\]\(([^)]+)\)")
# Numeric marker shape: `[<n>]`. Source numbers are turn-local and assigned by
# `_number_chunk`. Captured group 1 is the decimal source number.
_NUMERIC_CITATION_MARKER_RE = re.compile(r"\[(\d+)\]")

from rowter._agent import config
from rowter._agent.chat_model import (
    ChatModel,
    ChatModelError,
    ModelReasoningChunk,
    ModelRedactedReasoningChunk,
    ModelTextChunk,
    ModelToolCallReady,
    ModelTurnDone,
)
from rowter._agent.tools import Tool
from rowter._agent.integrations.communication.ask_user import ASK_USER_TOOL_NAME
from rowter._agent.integrations.memory.save_memory import SAVE_MEMORY_TOOL_NAME
from rowter._agent.types import (
    AgentEvent,
    AgentRequest,
    AgentResponse,
    AskUserRequested,
    ChatMessage,
    Done,
    ReasoningDelta,
    RedactedReasoning,
    SaveMemoryRequested,
    StreamError,
    TextDelta,
    ToolCallResult,
    ToolCallStart,
    add_model_usage,
)

from rowter._agent.prompts import (
    CHAT_MODEL_ERROR_MESSAGE,
    FINAL_SYNTHESIS_FAILED_MESSAGE,
    SYSTEM_PROMPT,
)


class RowterEngine:
    def __init__(
        self,
        *,
        tools: list[Tool],
        chat_model: ChatModel,
        system_prompt: str = SYSTEM_PROMPT,
    ) -> None:
        if not tools:
            raise ValueError("RowterEngine requires at least one tool")
        if not system_prompt.strip():
            raise ValueError("system_prompt must be non-empty")
        names = [t.name for t in tools]
        if len(set(names)) != len(names):
            raise ValueError(f"tool names must be unique, got {names}")
        self._tools = list(tools)
        self._tools_by_name = {t.name: t for t in tools}
        self._chat_model = chat_model
        self._system_prompt = system_prompt

    def stream(
        self,
        request: AgentRequest | list[ChatMessage],
        *,
        max_tool_calls: int = config.AGENT_MAX_TOOL_CALLS,
        max_results: int = config.AGENT_MAX_RESULTS,
        max_excerpt_chars: int = config.AGENT_MAX_EXCERPT_CHARS,
    ) -> Iterator[AgentEvent]:
        request = _normalize_request(
            request,
            max_tool_calls=max_tool_calls,
            max_results=max_results,
            max_excerpt_chars=max_excerpt_chars,
        )
        active_tools = self._resolve_active_tools(request.enabled_tools)
        active_tools_by_name = {t.name: t for t in active_tools}

        messages: list[ChatMessage] = [
            {"role": "system", "content": self._system_prompt},
            *request.messages,
        ]
        tool_records: list[dict[str, Any]] = []
        retrieved_chunks: dict[str, dict[str, Any]] = {}
        citation_number_by_id: dict[str, int] = {}
        citation_chunk_by_number: dict[int, dict[str, Any]] = {}
        tool_calls_made = 0
        over_budget_streak = 0
        usage_total = None

        while True:
            turn_text_parts: list[str] = []
            turn_tool_calls: list[ModelToolCallReady] = []
            try:
                for event in self._chat_model.stream(
                    messages=messages,
                    tools=[t.definition(request.max_results) for t in active_tools],
                ):
                    if isinstance(event, ModelTextChunk):
                        turn_text_parts.append(event.text)
                        yield TextDelta(text=event.text)
                        continue
                    if isinstance(event, ModelReasoningChunk):
                        yield ReasoningDelta(text=event.text, signature=event.signature)
                        continue
                    if isinstance(event, ModelRedactedReasoningChunk):
                        yield RedactedReasoning(data=event.data)
                        continue
                    if isinstance(event, ModelToolCallReady):
                        turn_tool_calls.append(event)
                        continue
                    if isinstance(event, ModelTurnDone):
                        usage_total = add_model_usage(usage_total, event.usage)
                        break
            except ChatModelError as exc:
                print(
                    f"chat model stream error ({self._chat_model.model}): {exc}",
                    file=sys.stderr,
                )
                yield StreamError(message=exc.user_message, code=exc.event_code)
                yield Done(
                    status="error",
                    citations=[],
                    answer=exc.user_message,
                    tool_calls=tool_records,
                    usage=usage_total,
                )
                return

            assistant_text = "".join(turn_text_parts)

            if turn_tool_calls:
                messages.append(_assistant_tool_call_message(assistant_text, turn_tool_calls))
                turn_only_over_budget = True
                for tool_call in turn_tool_calls:
                    if (
                        tool_call.name == ASK_USER_TOOL_NAME
                        and tool_call.name in active_tools_by_name
                    ):
                        questions, ask_error = _validate_ask_user_arguments(
                            tool_call.arguments
                        )
                        if ask_error is None:
                            # Fire-and-forget: yield the question to the caller,
                            # close the stream with awaiting_user. tool.call() is
                            # never invoked. Not counted against max_tool_calls.
                            yield AskUserRequested(
                                id=tool_call.id,
                                questions=questions,
                            )
                            yield Done(
                                status="awaiting_user",
                                citations=[],
                                answer="",
                                tool_calls=tool_records,
                                grounded=True,
                                usage=usage_total,
                            )
                            return

                        error = (
                            "tool budget exhausted; answer from retrieved chunks now"
                            if tool_calls_made >= request.max_tool_calls
                            else ask_error
                        )
                        if error == ask_error:
                            turn_only_over_budget = False

                        tool_records.append(_failed_tool_record(tool_call, error))
                        tool_calls_made += 1
                        yield ToolCallStart(
                            id=tool_call.id,
                            name=tool_call.name,
                            arguments=tool_call.arguments,
                        )
                        yield ToolCallResult(
                            id=tool_call.id,
                            ok=False,
                            chunks=None,
                            error=error,
                        )
                        messages.append(_tool_message(tool_call.id, f"ERROR: {error}"))
                        continue
                    if (
                        tool_call.name == SAVE_MEMORY_TOOL_NAME
                        and tool_call.name in active_tools_by_name
                    ):
                        items, save_error = _validate_save_memory_arguments(
                            tool_call.arguments
                        )
                        if save_error is None:
                            # Fire-and-forget: yield the save request to the
                            # caller, close the stream with awaiting_user.
                            # tool.call() is never invoked. Not counted against
                            # max_tool_calls.
                            yield SaveMemoryRequested(
                                id=tool_call.id,
                                items=items,
                            )
                            yield Done(
                                status="awaiting_user",
                                citations=[],
                                answer="",
                                tool_calls=tool_records,
                                grounded=True,
                                usage=usage_total,
                            )
                            return

                        error = (
                            "tool budget exhausted; answer from retrieved chunks now"
                            if tool_calls_made >= request.max_tool_calls
                            else save_error
                        )
                        if error == save_error:
                            turn_only_over_budget = False

                        tool_records.append(_failed_tool_record(tool_call, error))
                        tool_calls_made += 1
                        yield ToolCallStart(
                            id=tool_call.id,
                            name=tool_call.name,
                            arguments=tool_call.arguments,
                        )
                        yield ToolCallResult(
                            id=tool_call.id,
                            ok=False,
                            chunks=None,
                            error=error,
                        )
                        messages.append(_tool_message(tool_call.id, f"ERROR: {error}"))
                        continue
                    if tool_calls_made >= request.max_tool_calls:
                        # Budget exhausted: don't execute the tool, but feed a
                        # synthetic tool-error back to the model so it gets one
                        # more turn to synthesize an answer from chunks already
                        # retrieved. Count the attempt so a model that keeps
                        # trying tool calls still terminates.
                        error = "tool budget exhausted; answer from retrieved chunks now"
                        tool_records.append(_failed_tool_record(tool_call, error))
                        tool_calls_made += 1
                        yield ToolCallStart(id=tool_call.id, name=tool_call.name, arguments=tool_call.arguments)
                        yield ToolCallResult(id=tool_call.id, ok=False, chunks=None, error=error)
                        messages.append(_tool_message(tool_call.id, f"ERROR: {error}"))
                        continue

                    tool = active_tools_by_name.get(tool_call.name)
                    if tool is None:
                        error = f"unknown tool: {tool_call.name}"
                        tool_records.append(_failed_tool_record(tool_call, error))
                        tool_calls_made += 1
                        turn_only_over_budget = False
                        yield ToolCallStart(id=tool_call.id, name=tool_call.name, arguments=tool_call.arguments)
                        yield ToolCallResult(id=tool_call.id, ok=False, chunks=None, error=error)
                        messages.append(_tool_message(tool_call.id, f"ERROR: {error}"))
                        continue

                    turn_only_over_budget = False
                    yield ToolCallStart(id=tool_call.id, name=tool_call.name, arguments=tool_call.arguments)
                    try:
                        result = tool.call(
                            tool_call.arguments,
                            max_results=request.max_results,
                            max_excerpt_chars=request.max_excerpt_chars,
                        )
                    except Exception as exc:  # noqa: BLE001 - stream safety boundary.
                        error = _unexpected_tool_error(tool_call.name)
                        print(
                            f"tool call failed unexpectedly ({tool_call.name}):",
                            file=sys.stderr,
                        )
                        traceback.print_exception(
                            type(exc), exc, exc.__traceback__, file=sys.stderr
                        )
                        tool_records.append(_failed_tool_record(tool_call, error))
                        tool_calls_made += 1
                        yield ToolCallResult(
                            id=tool_call.id,
                            ok=False,
                            chunks=None,
                            error=error,
                        )
                        messages.append(_tool_message(tool_call.id, f"ERROR: {error}"))
                        continue
                    usage_total = add_model_usage(
                        usage_total,
                        result.usage,
                        include_peak=False,
                    )
                    returned_ids = [chunk["id"] for chunk in result.chunks]
                    stream_chunks: list[dict[str, Any]] = []
                    for raw_chunk in result.chunks:
                        base = _stream_chunk(raw_chunk)
                        if _produces_evidence(base):
                            stream_chunk = _number_chunk(
                                base,
                                number_by_id=citation_number_by_id,
                                chunk_by_number=citation_chunk_by_number,
                            )
                            retrieved_chunks.setdefault(
                                stream_chunk["id"], stream_chunk
                            )
                        else:
                            # Navigation ("browsed context"): no citation number,
                            # not added to the citation/retrieval maps.
                            stream_chunk = base
                        stream_chunks.append(stream_chunk)
                    record = {
                        "id": tool_call.id,
                        "name": tool_call.name,
                        "arguments": tool_call.arguments,
                        "ok": result.ok,
                        "error": result.error,
                        "returned_chunk_ids": returned_ids,
                        "chunks": stream_chunks,
                    }
                    tool_records.append(record)
                    tool_calls_made += 1
                    yield ToolCallResult(
                        id=tool_call.id,
                        ok=result.ok,
                        chunks=stream_chunks if result.ok else None,
                        error=result.error,
                    )
                    messages.append(
                        _tool_message(
                            tool_call.id,
                            _format_tool_result_for_model(
                                ok=result.ok,
                                error=result.error,
                                chunks=stream_chunks if result.ok else [],
                            ),
                        )
                    )
                if not turn_only_over_budget:
                    over_budget_streak = 0
                    continue
                over_budget_streak += 1
                if over_budget_streak >= 2:
                    # Model keeps calling tools after budget exhaustion.
                    # Terminate with whatever assistant_text accumulated.
                    verified_answer, verified_citations, grounded = _verify_citations(
                        assistant_text,
                        retrieved_chunks=retrieved_chunks,
                        citation_chunk_by_number=citation_chunk_by_number,
                    )
                    yield Done(
                        status="answered",
                        citations=verified_citations,
                        answer=verified_answer,
                        tool_calls=tool_records,
                        grounded=grounded,
                        usage=usage_total,
                    )
                    return
                continue

            if tool_records and not assistant_text.strip():
                if retrieved_chunks:
                    fallback_text_parts: list[str] = []
                    try:
                        for event in self._chat_model.stream(
                            messages=[
                                *messages,
                                _final_synthesis_message(),
                            ],
                            tools=[],
                        ):
                            if isinstance(event, ModelTextChunk):
                                fallback_text_parts.append(event.text)
                                yield TextDelta(text=event.text)
                                continue
                            if isinstance(event, ModelReasoningChunk):
                                yield ReasoningDelta(
                                    text=event.text,
                                    signature=event.signature,
                                )
                                continue
                            if isinstance(event, ModelRedactedReasoningChunk):
                                yield RedactedReasoning(data=event.data)
                                continue
                            if isinstance(event, ModelTurnDone):
                                usage_total = add_model_usage(usage_total, event.usage)
                                break
                    except ChatModelError as exc:
                        print(
                            f"chat model stream error ({self._chat_model.model}): {exc}",
                            file=sys.stderr,
                        )
                        yield StreamError(message=exc.user_message, code=exc.event_code)
                        yield Done(
                            status="error",
                            citations=[],
                            answer=exc.user_message,
                            tool_calls=tool_records,
                            grounded=False,
                            usage=usage_total,
                        )
                        return

                    fallback_text = "".join(fallback_text_parts)
                    if fallback_text.strip():
                        verified_answer, verified_citations, grounded = _verify_citations(
                            fallback_text,
                            retrieved_chunks=retrieved_chunks,
                            citation_chunk_by_number=citation_chunk_by_number,
                        )
                        yield Done(
                            status="answered",
                            citations=verified_citations,
                            answer=verified_answer,
                            tool_calls=tool_records,
                            grounded=grounded,
                            usage=usage_total,
                        )
                        return

                yield TextDelta(text=FINAL_SYNTHESIS_FAILED_MESSAGE)
                yield Done(
                    status="error",
                    citations=[],
                    answer=FINAL_SYNTHESIS_FAILED_MESSAGE,
                    tool_calls=tool_records,
                    grounded=False,
                    usage=usage_total,
                )
                return

            verified_answer, verified_citations, grounded = _verify_citations(
                assistant_text,
                retrieved_chunks=retrieved_chunks,
                citation_chunk_by_number=citation_chunk_by_number,
            )
            yield Done(
                status="answered",
                citations=verified_citations,
                answer=verified_answer,
                tool_calls=tool_records,
                grounded=grounded,
                usage=usage_total,
            )
            return

    def run(
        self,
        request: AgentRequest | list[ChatMessage],
        *,
        max_tool_calls: int = config.AGENT_MAX_TOOL_CALLS,
        max_results: int = config.AGENT_MAX_RESULTS,
        max_excerpt_chars: int = config.AGENT_MAX_EXCERPT_CHARS,
    ) -> AgentResponse:
        request = _normalize_request(
            request,
            max_tool_calls=max_tool_calls,
            max_results=max_results,
            max_excerpt_chars=max_excerpt_chars,
        )

        answer_chunks: list[str] = []
        pending: dict[str, dict[str, Any]] = {}
        tool_records: list[dict[str, Any]] = []
        status: str = "error"
        citations: list[dict[str, Any]] = []
        grounded: bool = True
        usage = None

        for event in self.stream(request):
            if isinstance(event, TextDelta):
                answer_chunks.append(event.text)
                continue
            if isinstance(event, ToolCallStart):
                record = {
                    "id": event.id,
                    "name": event.name,
                    "arguments": event.arguments,
                }
                pending[event.id] = record
                tool_records.append(record)
                continue
            if isinstance(event, ToolCallResult):
                record = pending.pop(event.id, None)
                if record is None:
                    record = {"id": event.id, "name": "", "arguments": {}}
                    tool_records.append(record)
                record["ok"] = event.ok
                record["error"] = event.error
                record["returned_chunk_ids"] = [c["id"] for c in (event.chunks or [])]
                if event.chunks is not None:
                    record["chunks"] = event.chunks
                continue
            if isinstance(event, Done):
                status = event.status
                citations = event.citations
                grounded = event.grounded
                usage = event.usage
                answer_chunks = [event.answer] if event.answer else answer_chunks
                continue
            if isinstance(event, StreamError):
                return AgentResponse(
                    status="error",
                    answer=event.message,
                    citations=[],
                    tool_calls=tool_records,
                    grounded=False,
                    usage=usage,
                )

        return AgentResponse(
            status=status,
            answer="".join(answer_chunks),
            citations=citations,
            tool_calls=tool_records,
            grounded=grounded,
            usage=usage,
        )

    def _resolve_active_tools(
        self, enabled: set[str] | None
    ) -> list[Tool]:
        if enabled is None:
            return self._tools
        unknown = enabled - set(self._tools_by_name)
        if unknown:
            raise ValueError(
                f"unknown tool(s) in enabled_tools: {sorted(unknown)}; "
                f"registered tools are {sorted(self._tools_by_name)}"
            )
        return [t for t in self._tools if t.name in enabled]


def _normalize_request(
    request: AgentRequest | list[ChatMessage],
    *,
    max_tool_calls: int,
    max_results: int,
    max_excerpt_chars: int,
) -> AgentRequest:
    if isinstance(request, AgentRequest):
        return request
    return AgentRequest(
        messages=request,
        max_tool_calls=max_tool_calls,
        max_results=max_results,
        max_excerpt_chars=max_excerpt_chars,
    )


def _assistant_tool_call_message(
    text: str, tool_calls: list[ModelToolCallReady]
) -> ChatMessage:
    return {
        "role": "assistant",
        "content": text,
        "tool_calls": [
            {
                "id": call.id,
                "type": "function",
                "function": {
                    "name": call.name,
                    "arguments": json.dumps(call.arguments),
                },
            }
            for call in tool_calls
        ],
    }


def _tool_message(tool_call_id: str, content: str) -> ChatMessage:
    return {"role": "tool", "tool_call_id": tool_call_id, "content": content}


def _unexpected_tool_error(tool_name: str) -> str:
    return f"Tool {tool_name!r} failed unexpectedly."


def _failed_tool_record(tool_call: ModelToolCallReady, error: str) -> dict[str, Any]:
    return {
        "id": tool_call.id,
        "name": tool_call.name,
        "arguments": tool_call.arguments,
        "ok": False,
        "error": error,
        "returned_chunk_ids": [],
    }


def _final_synthesis_message() -> ChatMessage:
    return {
        "role": "user",
        "content": (
            "Write the final answer now using only the retrieved chunks above. "
            "Do not call tools. Do not describe the search process. Include "
            "chunk citations in the exact required format for every factual claim."
        ),
    }


def _format_tool_result_for_model(
    *, ok: bool, error: str | None, chunks: list[dict[str, Any]]
) -> str:
    if not ok:
        return f"ERROR: {error}"
    sources: list[dict[str, Any]] = []
    browsed_context: list[dict[str, Any]] = []
    for chunk in chunks:
        payload = {
            "id": chunk["id"],
            "text": chunk["text"],
            "metadata": {
                "source": chunk["metadata"].get("source"),
                "heading": chunk["metadata"].get("heading"),
            },
        }
        if "citation_number" in chunk:
            sources.append(
                {"label": f"Source [{chunk['citation_number']}]", **payload}
            )
        else:
            browsed_context.append(
                {"label": "Browsed context (not citation evidence)", **payload}
            )
    return json.dumps(
        {"sources": sources, "browsed_context": browsed_context},
        ensure_ascii=False,
    )


def _validate_ask_user_arguments(
    arguments: dict[str, Any],
) -> tuple[list[dict[str, Any]], str | None]:
    questions = arguments.get("questions")
    if not isinstance(questions, list):
        return [], "invalid ask_user arguments: missing required 'questions' array"
    if not 1 <= len(questions) <= 4:
        return [], "invalid ask_user arguments: 'questions' must contain 1-4 items"

    for q_idx, question in enumerate(questions, start=1):
        if not isinstance(question, dict):
            return [], f"invalid ask_user arguments: question {q_idx} must be an object"
        if not isinstance(question.get("question"), str) or not question["question"].strip():
            return [], f"invalid ask_user arguments: question {q_idx} needs non-empty 'question'"
        if not isinstance(question.get("header"), str) or not question["header"].strip():
            return [], f"invalid ask_user arguments: question {q_idx} needs non-empty 'header'"
        if not isinstance(question.get("multiSelect"), bool):
            return [], f"invalid ask_user arguments: question {q_idx} needs boolean 'multiSelect'"

        options = question.get("options")
        if not isinstance(options, list):
            return [], (
                f"invalid ask_user arguments: question {q_idx} needs 0 or 2-4 'options'"
            )

        option_count = len(options)
        is_open_form = option_count == 0
        is_picker = 2 <= option_count <= 4
        if not (is_open_form or is_picker):
            return [], (
                f"invalid ask_user arguments: question {q_idx} needs 0 or 2-4 'options'"
            )

        if is_open_form and question["multiSelect"]:
            return [], (
                f"invalid ask_user arguments: question {q_idx} "
                "cannot be multi-select without options"
            )
        for opt_idx, option in enumerate(options, start=1):
            if not isinstance(option, dict):
                return [], (
                    f"invalid ask_user arguments: question {q_idx} option {opt_idx} "
                    "must be an object"
                )
            if not isinstance(option.get("label"), str) or not option["label"].strip():
                return [], (
                    f"invalid ask_user arguments: question {q_idx} option {opt_idx} "
                    "needs non-empty 'label'"
                )
            if (
                "description" in option
                and not isinstance(option.get("description"), str)
            ):
                return [], (
                    f"invalid ask_user arguments: question {q_idx} option {opt_idx} "
                    "has non-string 'description'"
                )

    return questions, None


def _validate_save_memory_arguments(
    arguments: dict[str, Any],
) -> tuple[list[dict[str, Any]], str | None]:
    raw_items = arguments.get("items")
    if raw_items is None:
        return [], "invalid save_memory arguments: missing required 'items' array"
    if not isinstance(raw_items, list) or not (1 <= len(raw_items) <= 5):
        return [], "invalid save_memory arguments: 'items' must contain 1-5 items"
    cleaned: list[dict[str, Any]] = []
    for item_idx, item in enumerate(raw_items, start=1):
        if not isinstance(item, dict):
            return [], f"invalid save_memory arguments: item {item_idx} must be an object"
        raw_content = item.get("content")
        if not isinstance(raw_content, str) or not raw_content.strip():
            return (
                [],
                f"invalid save_memory arguments: item {item_idx} needs non-empty 'content'",
            )
        content = raw_content.strip()
        if len(content) > 500:
            return (
                [],
                f"invalid save_memory arguments: item {item_idx} 'content' exceeds 500 characters",
            )
        entry: dict[str, Any] = {"content": content}
        if "replaces" in item:
            raw_replaces = item["replaces"]
            if not isinstance(raw_replaces, str) or not raw_replaces.strip():
                return (
                    [],
                    f"invalid save_memory arguments: item {item_idx} 'replaces' must be a non-empty string when present",
                )
            replaces = raw_replaces.strip()
            if len(replaces) > 500:
                return (
                    [],
                    f"invalid save_memory arguments: item {item_idx} 'replaces' exceeds 500 characters",
                )
            entry["replaces"] = replaces
        cleaned.append(entry)
    return cleaned, None


def _produces_evidence(chunk: dict[str, Any]) -> bool:
    # Navigation chunks must not be citation-numbered. They flag themselves two
    # ways: catalog_list via metadata.produces_evidence=False, and the knowledge
    # wiki index via a top-level produces_evidence=False (preserved by
    # _stream_chunk). Anything else (including chunks with no flag, e.g. plain
    # vector_search) defaults to evidence.
    if chunk.get("produces_evidence") is False:
        return False
    return chunk.get("metadata", {}).get("produces_evidence") is not False


def _stream_chunk(chunk: dict[str, Any]) -> dict[str, Any]:
    streamed = {
        "id": chunk["id"],
        "text": chunk["text_excerpt"],
        "similarity": chunk["similarity"],
        "metadata": {
            **chunk["metadata"],
            "source": chunk["source"],
            "heading": chunk["heading"] or "",
        },
    }
    if chunk.get("produces_evidence") is False:
        streamed["produces_evidence"] = False
    return streamed


def _number_chunk(
    chunk: dict[str, Any],
    *,
    number_by_id: dict[str, int],
    chunk_by_number: dict[int, dict[str, Any]],
) -> dict[str, Any]:
    chunk_id = chunk["id"]
    number = number_by_id.get(chunk_id)
    if number is None:
        number = len(number_by_id) + 1
        number_by_id[chunk_id] = number
    numbered = {**chunk, "citation_number": number}
    chunk_by_number.setdefault(number, numbered)
    return numbered


def _verify_citations(
    answer: str,
    *,
    retrieved_chunks: dict[str, dict[str, Any]],
    citation_chunk_by_number: dict[int, dict[str, Any]],
) -> tuple[str, list[dict[str, Any]], bool]:
    # Accepts both new numeric markers (`[1]`) and legacy `[chunk_N](id)`
    # markdown links. Numeric markers map to chunks via the turn-local source
    # map; legacy markers map by id. Unknown markers are stripped and flip
    # grounded=False. A retrieval-backed answer with zero verified markers is
    # also reported as ungrounded so the UI can flag it as unverified.
    grounded = True
    verified: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    def accept(chunk: dict[str, Any]) -> None:
        chunk_id = chunk["id"]
        if chunk_id in seen_ids:
            return
        seen_ids.add(chunk_id)
        verified.append(chunk)

    def replace_numeric(match: re.Match[str]) -> str:
        nonlocal grounded
        number = int(match.group(1))
        chunk = citation_chunk_by_number.get(number)
        if chunk is None:
            grounded = False
            return match.group(0)
        accept(chunk)
        return match.group(0)

    cleaned = _NUMERIC_CITATION_MARKER_RE.sub(replace_numeric, answer)

    def replace_legacy(match: re.Match[str]) -> str:
        nonlocal grounded
        marker_id = match.group(1)
        chunk = retrieved_chunks.get(marker_id)
        if chunk is None:
            grounded = False
            return ""
        accept(chunk)
        return match.group(0)

    cleaned = _LEGACY_CITATION_MARKER_RE.sub(replace_legacy, cleaned)
    if retrieved_chunks and not verified:
        grounded = False
    return cleaned, verified, grounded
