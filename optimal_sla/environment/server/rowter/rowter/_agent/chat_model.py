"""Chat model protocol and OpenRouter adapter."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, NamedTuple, Protocol

from rowter._agent import config
from rowter._agent.prompts import (
    CHAT_MODEL_AUTH_ERROR_MESSAGE,
    CHAT_MODEL_ERROR_MESSAGE,
)
from rowter._agent.types import ChatMessage, ModelResponse, ModelToolCall, ModelUsage


class ModelTextChunk(NamedTuple):
    text: str


class ModelToolCallReady(NamedTuple):
    id: str
    name: str
    arguments: dict[str, Any]


class ModelReasoningChunk(NamedTuple):
    text: str
    signature: str | None = None


class ModelRedactedReasoningChunk(NamedTuple):
    data: str


class ModelTurnDone(NamedTuple):
    finish_reason: str | None
    usage: ModelUsage | None = None


ModelStreamEvent = (
    ModelTextChunk
    | ModelToolCallReady
    | ModelReasoningChunk
    | ModelRedactedReasoningChunk
    | ModelTurnDone
)


class ChatModelError(RuntimeError):
    """Raised when a chat model cannot return a usable response."""

    user_message: str = CHAT_MODEL_ERROR_MESSAGE
    event_code: str | None = None


class ChatModelAuthError(ChatModelError):
    """Raised when the upstream provider rejects authentication (HTTP 401).

    Subclass of ChatModelError so existing `except ChatModelError` handlers
    keep working; lets specific callers branch on the auth case to surface a
    targeted "API key invalid" message to the UI.
    """

    user_message = CHAT_MODEL_AUTH_ERROR_MESSAGE
    event_code = "invalid_api_key"


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    parameters: dict[str, Any]


class ChatModel(Protocol):
    model: str

    def complete(
        self,
        messages: list[ChatMessage],
        tools: list[ToolDefinition],
    ) -> ModelResponse: ...

    def stream(
        self,
        messages: list[ChatMessage],
        tools: list[ToolDefinition],
    ) -> "Iterator[ModelStreamEvent]": ...


class OpenAICompatibleChatModel:
    """Chat client for any OpenAI-compatible /chat/completions endpoint.

    Base implementation for OpenRouterChatModel (keyed, OpenRouter gateway) and
    LocalOpenAIChatModel (keyless, local base). Also constructed directly for
    user-configured providers. Sends a Bearer header only when a key is present,
    and the OpenRouter `reasoning` extension only when `supports_reasoning`.
    """

    def __init__(
        self,
        model: str,
        *,
        base_url: str,
        api_key: str | None = None,
        timeout: float = config.CHAT_TIMEOUT_S,
        supports_reasoning: bool = False,
        require_api_key: bool = False,
        missing_key_message: str | None = None,
        error_label: str | None = None,
    ) -> None:
        self.model = model
        self.timeout = timeout
        self._api_key = api_key
        self._chat_url = f"{base_url.rstrip('/')}/chat/completions"
        self._supports_reasoning = supports_reasoning
        self._require_api_key = require_api_key
        self._missing_key_message = missing_key_message
        self._error_label = error_label

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def _ensure_key(self) -> None:
        if self._require_api_key and not self._api_key:
            raise ChatModelError(self._missing_key_message or "API key not set.")

    def _relabel(self, exc: ChatModelError) -> ChatModelError:
        if self._error_label:
            return type(exc)(f"{self._error_label}: {exc}")
        return exc

    def complete(
        self,
        messages: list[ChatMessage],
        tools: list[ToolDefinition],
    ) -> ModelResponse:
        import requests

        self._ensure_key()
        try:
            response = requests.post(
                self._chat_url,
                headers=self._headers(),
                json=_request_payload(
                    model=self.model,
                    messages=messages,
                    tools=tools,
                    supports_reasoning=self._supports_reasoning,
                ),
                timeout=self.timeout,
            )
            _raise_for_status(response)
            return _parse_response(response.json())
        except ChatModelError as exc:
            raise self._relabel(exc) from exc
        except requests.RequestException as exc:
            raise self._relabel(ChatModelError(str(exc))) from exc
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise self._relabel(ChatModelError(f"Malformed chat response: {exc}")) from exc

    def stream(
        self,
        messages: list[ChatMessage],
        tools: list[ToolDefinition],
    ) -> Iterator[ModelStreamEvent]:
        import requests

        self._ensure_key()
        try:
            response = requests.post(
                self._chat_url,
                headers=self._headers(),
                json=_request_payload(
                    model=self.model,
                    messages=messages,
                    tools=tools,
                    stream=True,
                    supports_reasoning=self._supports_reasoning,
                ),
                stream=True,
                timeout=self.timeout,
            )
            _raise_for_status(response)
        except ChatModelError as exc:
            raise self._relabel(exc) from exc
        except requests.RequestException as exc:
            raise self._relabel(ChatModelError(str(exc))) from exc

        try:
            yield from _parse_sse_stream(response)
        except ChatModelError as exc:
            raise self._relabel(exc) from exc


class OpenRouterChatModel(OpenAICompatibleChatModel):
    """OpenRouter gateway: Bearer key from env, reasoning extension supported."""

    def __init__(
        self,
        model: str = config.DEFAULT_CHAT_MODEL,
        api_key: str | None = None,
        timeout: float = config.CHAT_TIMEOUT_S,
    ) -> None:
        super().__init__(
            model,
            base_url=config.OPENROUTER_BASE_URL,
            api_key=api_key or os.environ.get(config.ENV_OPENROUTER_API_KEY),
            timeout=timeout,
            supports_reasoning=_supports_reasoning(model),
            require_api_key=True,
            missing_key_message=(
                f"{config.ENV_OPENROUTER_API_KEY} not set. Pass api_key= or set the env var."
            ),
        )


class LocalOpenAIChatModel(OpenAICompatibleChatModel):
    """Local OpenAI-compatible endpoint: no auth header, errors labelled."""

    def __init__(
        self,
        model: str = config.DEFAULT_LOCAL_CHAT_MODEL,
        base_url: str = config.LOCAL_OPENAI_BASE_URL,
        timeout: float = config.CHAT_TIMEOUT_S,
    ) -> None:
        super().__init__(
            model,
            base_url=base_url,
            api_key=None,
            timeout=timeout,
            supports_reasoning=False,
            error_label="local OpenAI-compatible chat endpoint failed",
        )


def _raise_for_status(response: Any) -> None:
    import requests

    try:
        response.raise_for_status()
    except requests.HTTPError as exc:
        detail = _response_error_detail(response)
        message = f"{exc}; response: {detail}" if detail else str(exc)
        status_code = getattr(getattr(exc, "response", None), "status_code", None)
        if status_code == 401:
            raise ChatModelAuthError(message) from exc
        raise ChatModelError(message) from exc


def _response_error_detail(response: Any) -> str:
    text = getattr(response, "text", "")
    if not isinstance(text, str):
        return ""
    detail = " ".join(text.split())
    if len(detail) > 500:
        detail = f"{detail[:500]}..."
    return detail


def _parse_sse_stream(response: Any) -> Iterator[ModelStreamEvent]:
    import requests

    partial_tool_calls: dict[int, dict[str, Any]] = {}
    reasoning_so_far = ""
    pending_finish_reason: str | None = None
    pending_usage: ModelUsage | None = None

    try:
        for raw_line in response.iter_lines(decode_unicode=False):
            if isinstance(raw_line, bytes):
                raw_line = raw_line.decode("utf-8")
            if not raw_line:
                continue
            # SSE comment lines (keep-alives like ": OPENROUTER PROCESSING") start with ':'.
            if raw_line.startswith(":"):
                continue
            if not raw_line.startswith("data:"):
                continue
            line = raw_line[5:].lstrip()
            if line == "[DONE]":
                if pending_finish_reason is not None:
                    yield ModelTurnDone(
                        finish_reason=pending_finish_reason,
                        usage=pending_usage,
                    )
                return

            try:
                chunk = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ChatModelError(f"Malformed SSE line: {exc}") from exc

            usage = _parse_usage(chunk.get("usage"))
            if usage is not None:
                pending_usage = usage
                if not chunk.get("choices"):
                    continue

            choice = (chunk.get("choices") or [{}])[0]
            delta = choice.get("delta") or {}

            reasoning_details = delta.get("reasoning_details")
            reasoning = delta.get("reasoning") or delta.get("reasoning_content")
            if isinstance(reasoning, str) and reasoning:
                increment, reasoning_so_far = _reasoning_increment(reasoning, reasoning_so_far)
                if increment:
                    yield ModelReasoningChunk(
                        text=increment,
                        signature=_first_reasoning_signature(reasoning_details),
                    )

            for reasoning_event in _parse_reasoning_details(reasoning_details):
                if isinstance(reasoning_event, ModelReasoningChunk):
                    increment, reasoning_so_far = _reasoning_increment(
                        reasoning_event.text,
                        reasoning_so_far,
                    )
                    if increment:
                        yield ModelReasoningChunk(
                            text=increment,
                            signature=reasoning_event.signature,
                        )
                    continue
                yield reasoning_event

            content = delta.get("content")
            if content:
                yield ModelTextChunk(text=content)

            for tc in delta.get("tool_calls") or []:
                index = tc.get("index", 0)
                slot = partial_tool_calls.setdefault(index, {"id": "", "name": "", "args": ""})
                if tc.get("id"):
                    slot["id"] = tc["id"]
                fn = tc.get("function") or {}
                if fn.get("name"):
                    slot["name"] = fn["name"]
                if fn.get("arguments"):
                    slot["args"] += fn["arguments"]

            finish_reason = choice.get("finish_reason")
            if finish_reason is not None:
                for index in sorted(partial_tool_calls.keys()):
                    slot = partial_tool_calls[index]
                    try:
                        args = json.loads(slot["args"]) if slot["args"] else {}
                    except json.JSONDecodeError:
                        args = {"_raw_arguments": slot["args"]}
                    yield ModelToolCallReady(id=slot["id"], name=slot["name"], arguments=args)
                partial_tool_calls.clear()
                pending_finish_reason = finish_reason
        if pending_finish_reason is not None:
            yield ModelTurnDone(finish_reason=pending_finish_reason, usage=pending_usage)
    except requests.RequestException as exc:
        raise ChatModelError(str(exc)) from exc


def _parse_usage(raw: Any) -> ModelUsage | None:
    if not isinstance(raw, dict):
        return None
    completion_details = raw.get("completion_tokens_details") or {}
    if not isinstance(completion_details, dict):
        completion_details = {}
    prompt_details = raw.get("prompt_tokens_details") or {}
    if not isinstance(prompt_details, dict):
        prompt_details = {}
    prompt_tokens = raw.get("prompt_tokens")
    return ModelUsage(
        prompt_tokens=prompt_tokens if isinstance(prompt_tokens, int) else None,
        completion_tokens=(
            raw.get("completion_tokens")
            if isinstance(raw.get("completion_tokens"), int)
            else None
        ),
        total_tokens=raw.get("total_tokens") if isinstance(raw.get("total_tokens"), int) else None,
        reasoning_tokens=(
            completion_details.get("reasoning_tokens")
            if isinstance(completion_details.get("reasoning_tokens"), int)
            else None
        ),
        cached_tokens=(
            prompt_details.get("cached_tokens")
            if isinstance(prompt_details.get("cached_tokens"), int)
            else None
        ),
        cache_write_tokens=(
            prompt_details.get("cache_write_tokens")
            if isinstance(prompt_details.get("cache_write_tokens"), int)
            else None
        ),
        cost=raw.get("cost") if isinstance(raw.get("cost"), int | float) else None,
        peak_prompt_tokens=prompt_tokens if isinstance(prompt_tokens, int) else None,
    )


def _tool_payload(tool: ToolDefinition) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.parameters,
        },
    }


def _supports_reasoning(model: str) -> bool:
    return model in config.REASONING_CAPABLE_MODELS


def _reasoning_increment(candidate: str, current: str) -> tuple[str, str]:
    for k in range(min(len(candidate), len(current)), -1, -1):
        if current.endswith(candidate[:k]):
            tail = candidate[k:]
            return tail, current + tail
    return candidate, current + candidate


def _parse_reasoning_details(details: Any) -> Iterator[ModelStreamEvent]:
    if not isinstance(details, list):
        return
    for detail in details:
        if not isinstance(detail, dict):
            continue
        text = detail.get("text") or detail.get("summary")
        if isinstance(text, str) and text:
            signature = detail.get("signature")
            yield ModelReasoningChunk(
                text=text,
                signature=signature if isinstance(signature, str) else None,
            )
            continue
        data = detail.get("data")
        if isinstance(data, str) and data:
            yield ModelRedactedReasoningChunk(data=data)


def _first_reasoning_signature(details: Any) -> str | None:
    if not isinstance(details, list):
        return None
    for detail in details:
        if not isinstance(detail, dict):
            continue
        signature = detail.get("signature")
        if isinstance(signature, str) and signature:
            return signature
    return None


def _request_payload(
    *,
    model: str,
    messages: list[ChatMessage],
    tools: list[ToolDefinition],
    stream: bool = False,
    supports_reasoning: bool = False,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"model": model, "messages": messages}
    if supports_reasoning:
        # Streaming surfaces the reasoning trace in the UI. Non-streaming
        # callers (titler, summarizer, knowledge build) read `message.content`
        # as the whole answer, so exclude reasoning there — otherwise
        # providers may inline chain-of-thought into content.
        payload["reasoning"] = {"effort": "medium", "exclude": not stream}
    if tools:
        payload["tools"] = [_tool_payload(tool) for tool in tools]
        payload["tool_choice"] = "auto"
    if stream:
        payload["stream"] = True
    return payload


def _parse_response(data: dict[str, Any]) -> ModelResponse:
    choice = data["choices"][0]
    message = choice.get("message") or {}
    return ModelResponse(
        content=message.get("content") or "",
        tool_calls=_parse_tool_calls(message.get("tool_calls") or []),
        finish_reason=choice.get("finish_reason"),
        usage=_parse_usage(data.get("usage")),
    )


def _parse_tool_calls(raw_calls: list[dict[str, Any]]) -> list[ModelToolCall]:
    calls = []
    for raw in raw_calls:
        function = raw.get("function") or {}
        raw_arguments = function.get("arguments") or "{}"
        try:
            arguments = json.loads(raw_arguments)
        except json.JSONDecodeError:
            arguments = {"_raw_arguments": raw_arguments}
        calls.append(
            ModelToolCall(
                id=raw["id"],
                name=function["name"],
                arguments=arguments,
            )
        )
    return calls
