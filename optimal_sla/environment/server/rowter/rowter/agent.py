from __future__ import annotations

import json as _json
import sys
import time
import uuid
from dataclasses import asdict
from typing import Iterator

from rowter._agent import (
    AgentRequest,
    AskUserRequested as AgentAskUserRequested,
    Done,
    RowterEngine,
    ReasoningDelta as AgentReasoningDelta,
    RedactedReasoning as AgentRedactedReasoning,
    SaveMemoryRequested as AgentSaveMemoryRequested,
    StreamError,
    TextDelta as AgentTextDelta,
    ToolCallResult,
    ToolCallStart,
)
from rowter._agent.types import ModelUsage, add_model_usage
from rowter._agent.integrations.communication.ask_user import ASK_USER_TOOL_NAME
from rowter._agent.chat_model import (
    ChatModelError,
    ModelReasoningChunk,
    ModelRedactedReasoningChunk,
    ModelTextChunk,
    ModelTurnDone,
)

from rowter.events import (
    AskUserRequested,
    CitationVerificationCompleted,
    ModelTurnStarted,
    ReasoningDelta,
    RedactedReasoning,
    RunCompleted,
    RunErrored,
    RunStarted,
    SaveMemoryRequested,
    TextDelta,
    ToolCallCompleted,
    ToolCallStarted,
    TraceFinalized,
)
from rowter.profiles import AgentProfile, DEFAULT_UI_PROFILE, profile_for_id
from rowter.requests import RowterRequest, RowterResponse
from rowter.runtime import RowterRuntime
from rowter.trace import RowterTrace, hash_tool_definitions


ROWTER_VERSION = "0.1.0"


class RowterAgent:
    def __init__(self, *, runtime: RowterRuntime) -> None:
        self.runtime = runtime

    def describe_tools(self) -> list[dict[str, str]]:
        return self.runtime.describe_tools()

    def health(self) -> dict:
        return self.runtime.health()

    def validate_request(self, request: RowterRequest) -> None:
        self._validate(request, self._profile_for_request(request))

    def _validate(self, request: RowterRequest, profile: AgentProfile) -> None:
        if request.model is not None and request.model not in profile.allowed_models:
            raise ValueError(f"Unsupported model: {request.model}")

    def _enabled_tools(self, request: RowterRequest) -> set[str] | None:
        """Effective enabled tools, sanitized to the runtime's known set.

        Unknown names (a stale client selection — e.g. a write_page_* tool left
        enabled after "Rowter can edit" is turned off, or a removed wiki) are
        dropped rather than rejected, so a drifted selection degrades to the
        valid subset instead of 500-ing the whole chat.
        """
        requested = _effective_enabled_tools(request)
        if requested is None:
            return None
        return requested & self.runtime.known_tool_names()

    def _profile_for_request(self, request: RowterRequest) -> AgentProfile:
        if isinstance(request.profile, AgentProfile):
            return request.profile
        base = self.runtime.profile
        if request.profile in {DEFAULT_UI_PROFILE.id, base.id}:
            return base
        return profile_for_id(request.profile, base_profile=base)

    def stream_chat(self, request: RowterRequest) -> Iterator:
        profile = self._profile_for_request(request)
        self._validate(request, profile)
        run_id = uuid.uuid4().hex
        start_ms = _now_ms()
        model_id = request.model or profile.default_model
        system_prompt = profile.system_prompt
        if request.system_prompt_extension:
            system_prompt = f"{system_prompt}\n\n{request.system_prompt_extension}"
        enabled_tools = self._enabled_tools(request)
        snapshots = self.runtime.tool_definition_snapshots(
            enabled_tools=enabled_tools,
            max_results=profile.max_results,
        )
        enabled_tool_names = [snapshot.name for snapshot in snapshots]
        trace_events: list[dict] = []
        ordinal = 0
        timings: dict = {
            "run": {"start_ms": start_ms, "end_ms": start_ms},
            "model_turns": [],
            "tool_calls": [],
            "trace_finalized_ms": start_ms,
        }
        tool_call_starts: dict[str, int] = {}

        def emit(event):
            nonlocal ordinal
            trace_events.append(asdict(event))
            ordinal += 1
            return event

        def finalize_trace(
            *,
            citations: list[dict],
            tool_calls: list[dict],
            grounded: bool,
            usage: ModelUsage | None = None,
        ) -> RowterTrace:
            finalized_ms = _now_ms()
            timings["run"]["end_ms"] = finalized_ms
            if timings["model_turns"]:
                timings["model_turns"][-1]["end_ms"] = finalized_ms
            timings["trace_finalized_ms"] = finalized_ms
            return RowterTrace(
                run_id=run_id,
                rowter_version=ROWTER_VERSION,
                profile=profile.id,
                model=model_id,
                prompt_id=profile.prompt_id,
                enabled_tools=enabled_tool_names,
                tool_definitions_hash=hash_tool_definitions(snapshots),
                budgets={
                    "max_tool_calls": profile.max_tool_calls,
                    "max_results": profile.max_results,
                    "max_excerpt_chars": profile.max_excerpt_chars,
                },
                events=list(trace_events),
                citations=citations,
                tool_calls=tool_calls,
                grounded=grounded,
                usage=usage.to_dict() if usage is not None else None,
                timings=timings,
            )

        yield emit(
            RunStarted(
                run_id=run_id,
                ordinal=ordinal,
                timestamp_ms=start_ms,
                profile=profile.id,
                prompt_id=profile.prompt_id,
                model=model_id,
                enabled_tools=enabled_tool_names,
            )
        )
        model_turn_start_ms = _now_ms()
        timings["model_turns"].append(
            {"start_ms": model_turn_start_ms, "end_ms": model_turn_start_ms}
        )
        yield emit(
            ModelTurnStarted(
                run_id=run_id,
                ordinal=ordinal,
                timestamp_ms=model_turn_start_ms,
            )
        )

        if enabled_tools == set():
            answer_parts: list[str] = []
            usage_total: ModelUsage | None = None
            chat_model = self.runtime.chat_model(request.model)
            try:
                for event in chat_model.stream(
                    messages=[
                        {"role": "system", "content": system_prompt},
                        *request.messages,
                    ],
                    tools=[],
                ):
                    if isinstance(event, ModelTextChunk):
                        answer_parts.append(event.text)
                        yield emit(
                            TextDelta(
                                run_id=run_id,
                                ordinal=ordinal,
                                timestamp_ms=_now_ms(),
                                text=event.text,
                            )
                        )
                        continue
                    if isinstance(event, ModelReasoningChunk):
                        yield emit(
                            ReasoningDelta(
                                run_id=run_id,
                                ordinal=ordinal,
                                timestamp_ms=_now_ms(),
                                text=event.text,
                                signature=event.signature,
                            )
                        )
                        continue
                    if isinstance(event, ModelRedactedReasoningChunk):
                        yield emit(
                            RedactedReasoning(
                                run_id=run_id,
                                ordinal=ordinal,
                                timestamp_ms=_now_ms(),
                                data=event.data,
                            )
                        )
                        continue
                    if isinstance(event, ModelTurnDone):
                        usage_total = add_model_usage(usage_total, event.usage)
                        break
            except ChatModelError as exc:
                print(
                    f"rowter chat model stream error ({chat_model.model}): {exc}",
                    file=sys.stderr,
                )
                error_event = RunErrored(
                    run_id=run_id,
                    ordinal=ordinal,
                    timestamp_ms=_now_ms(),
                    message=exc.user_message,
                    code=exc.event_code,
                )
                yield emit(error_event)
                trace = finalize_trace(
                    citations=[],
                    tool_calls=[],
                    grounded=False,
                    usage=usage_total,
                )
                yield TraceFinalized(
                    run_id=run_id,
                    ordinal=ordinal,
                    timestamp_ms=trace.timings["trace_finalized_ms"],
                    trace=trace,
                )
                return

            answer = "".join(answer_parts)
            yield emit(
                CitationVerificationCompleted(
                    run_id=run_id,
                    ordinal=ordinal,
                    timestamp_ms=_now_ms(),
                    citations=[],
                    grounded=True,
                )
            )
            yield emit(
                RunCompleted(
                    run_id=run_id,
                    ordinal=ordinal,
                    timestamp_ms=_now_ms(),
                    status="answered",
                    answer=answer,
                    grounded=True,
                    usage=usage_total.to_dict() if usage_total is not None else None,
                )
            )
            trace = finalize_trace(
                citations=[],
                tool_calls=[],
                grounded=True,
                usage=usage_total,
            )
            yield TraceFinalized(
                run_id=run_id,
                ordinal=ordinal,
                timestamp_ms=trace.timings["trace_finalized_ms"],
                trace=trace,
            )
            return

        tools = self.runtime.tools(enabled_tools)
        chat_model = self.runtime.chat_model(request.model)
        agent = RowterEngine(
            tools=tools,
            chat_model=chat_model,
            system_prompt=system_prompt,
        )
        agent_request = AgentRequest(
            messages=_inject_synthetic_ask_user_result(request.messages),
            max_tool_calls=profile.max_tool_calls,
            max_results=profile.max_results,
            max_excerpt_chars=profile.max_excerpt_chars,
            enabled_tools=enabled_tools,
        )
        for event in agent.stream(agent_request):
            now_ms = _now_ms()
            if isinstance(event, ToolCallStart):
                tool_call_starts[event.id] = now_ms
                yield emit(
                    ToolCallStarted(
                        run_id=run_id,
                        ordinal=ordinal,
                        timestamp_ms=now_ms,
                        id=event.id,
                        name=event.name,
                        arguments=event.arguments,
                    )
                )
                continue
            if isinstance(event, ToolCallResult):
                start = tool_call_starts.pop(event.id, now_ms)
                timings["tool_calls"].append(
                    {
                        "id": event.id,
                        "name": _tool_name_for_result(event, trace_events),
                        "start_ms": start,
                        "end_ms": now_ms,
                    }
                )
                yield emit(
                    ToolCallCompleted(
                        run_id=run_id,
                        ordinal=ordinal,
                        timestamp_ms=now_ms,
                        id=event.id,
                        ok=event.ok,
                        chunks=event.chunks,
                        error=event.error,
                    )
                )
                continue
            if isinstance(event, AgentTextDelta):
                yield emit(
                    TextDelta(
                        run_id=run_id,
                        ordinal=ordinal,
                        timestamp_ms=now_ms,
                        text=event.text,
                    )
                )
                continue
            if isinstance(event, AgentReasoningDelta):
                yield emit(
                    ReasoningDelta(
                        run_id=run_id,
                        ordinal=ordinal,
                        timestamp_ms=now_ms,
                        text=event.text,
                        signature=event.signature,
                    )
                )
                continue
            if isinstance(event, AgentRedactedReasoning):
                yield emit(
                    RedactedReasoning(
                        run_id=run_id,
                        ordinal=ordinal,
                        timestamp_ms=now_ms,
                        data=event.data,
                    )
                )
                continue
            if isinstance(event, AgentAskUserRequested):
                yield emit(
                    AskUserRequested(
                        run_id=run_id,
                        ordinal=ordinal,
                        timestamp_ms=now_ms,
                        id=event.id,
                        questions=event.questions,
                    )
                )
                continue
            if isinstance(event, AgentSaveMemoryRequested):
                yield emit(
                    SaveMemoryRequested(
                        run_id=run_id,
                        ordinal=ordinal,
                        timestamp_ms=now_ms,
                        id=event.id,
                        items=event.items,
                    )
                )
                continue
            if isinstance(event, StreamError):
                yield emit(
                    RunErrored(
                        run_id=run_id,
                        ordinal=ordinal,
                        timestamp_ms=now_ms,
                        message=event.message,
                        code=event.code,
                    )
                )
                trace = finalize_trace(
                    citations=[],
                    tool_calls=[],
                    grounded=False,
                )
                yield TraceFinalized(
                    run_id=run_id,
                    ordinal=ordinal,
                    timestamp_ms=trace.timings["trace_finalized_ms"],
                    trace=trace,
                )
                return
            if isinstance(event, Done):
                if event.status == "awaiting_user":
                    yield emit(
                        RunCompleted(
                            run_id=run_id,
                            ordinal=ordinal,
                            timestamp_ms=_now_ms(),
                            status="awaiting_user",
                            answer="",
                            grounded=True,
                            usage=event.usage.to_dict() if event.usage is not None else None,
                        )
                    )
                    trace = finalize_trace(
                        citations=[],
                        tool_calls=event.tool_calls,
                        grounded=True,
                        usage=event.usage,
                    )
                    yield TraceFinalized(
                        run_id=run_id,
                        ordinal=ordinal,
                        timestamp_ms=trace.timings["trace_finalized_ms"],
                        trace=trace,
                    )
                    return
                yield emit(
                    CitationVerificationCompleted(
                        run_id=run_id,
                        ordinal=ordinal,
                        timestamp_ms=now_ms,
                        citations=event.citations,
                        grounded=event.grounded,
                    )
                )
                yield emit(
                    RunCompleted(
                        run_id=run_id,
                        ordinal=ordinal,
                        timestamp_ms=_now_ms(),
                        status=event.status,
                        answer=event.answer,
                        grounded=event.grounded,
                        usage=event.usage.to_dict() if event.usage is not None else None,
                    )
                )
                trace = finalize_trace(
                    citations=event.citations,
                    tool_calls=event.tool_calls,
                    grounded=event.grounded,
                    usage=event.usage,
                )
                yield TraceFinalized(
                    run_id=run_id,
                    ordinal=ordinal,
                    timestamp_ms=trace.timings["trace_finalized_ms"],
                    trace=trace,
                )
                return

    def run_chat(self, request: RowterRequest) -> RowterResponse:
        completed: RunCompleted | None = None
        errored: RunErrored | None = None
        trace: RowterTrace | None = None
        for event in self.stream_chat(request):
            if isinstance(event, RunCompleted):
                completed = event
                continue
            if isinstance(event, RunErrored):
                errored = event
                continue
            if isinstance(event, TraceFinalized):
                trace = event.trace

        if trace is None:
            raise RuntimeError("Rowter stream ended without a finalized trace")
        if completed is not None:
            return RowterResponse(
                status=completed.status,
                answer=completed.answer,
                citations=trace.citations,
                tool_calls=trace.tool_calls,
                grounded=completed.grounded,
                trace=trace,
                usage=trace.usage,
            )
        if errored is not None:
            return RowterResponse(
                status="error",
                answer=errored.message,
                citations=trace.citations,
                tool_calls=trace.tool_calls,
                grounded=False,
                trace=trace,
                usage=trace.usage,
            )
        raise RuntimeError("Rowter stream ended without a terminal event")


def _effective_enabled_tools(request: RowterRequest) -> set[str] | None:
    if request.enabled_tools is not None:
        return set(request.enabled_tools)
    return None


def _tool_name_for_result(result: ToolCallResult, trace_events: list[dict]) -> str:
    for event in reversed(trace_events):
        if (
            event.get("type") == "tool_call_started"
            and event.get("id") == result.id
            and isinstance(event.get("name"), str)
        ):
            return event["name"]
    return ""


def _now_ms() -> int:
    return int(time.time() * 1000)


def _inject_synthetic_ask_user_result(
    messages: list[dict],
) -> list[dict]:
    """If the most recent assistant message contains an ask_user tool_call
    that has no paired tool_result later in the message list, inject one.

    This keeps the OpenAI tool-call protocol valid across turns. The
    synthetic result carries no semantic content — the actual answers
    are in the next user message as Q:/A: plain text.
    """
    last_assistant_idx = -1
    for i, msg in enumerate(messages):
        if msg.get("role") == "assistant":
            last_assistant_idx = i
    if last_assistant_idx < 0:
        return messages

    assistant = messages[last_assistant_idx]
    tool_calls = assistant.get("tool_calls") or []
    ask_call_id: str | None = None
    for call in tool_calls:
        func = call.get("function") or {}
        if func.get("name") == ASK_USER_TOOL_NAME:
            ask_call_id = call.get("id")
            break
    if ask_call_id is None:
        return messages

    # Is there already a tool_result for this id later in the list?
    for msg in messages[last_assistant_idx + 1 :]:
        if msg.get("role") == "tool" and msg.get("tool_call_id") == ask_call_id:
            return messages

    synthetic = {
        "role": "tool",
        "tool_call_id": ask_call_id,
        "content": _json.dumps({"status": "answered_in_next_message"}),
    }
    return [
        *messages[: last_assistant_idx + 1],
        synthetic,
        *messages[last_assistant_idx + 1 :],
    ]
