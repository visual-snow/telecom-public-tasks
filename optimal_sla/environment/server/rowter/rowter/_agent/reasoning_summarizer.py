"""Past-tense one-sentence summaries of reasoning + tool traces.

`ReasoningSummarizer` mirrors `ChatTitler`: takes a `ChatModel`, runs a
single LLM call with a tight system prompt, and postprocesses the
result. Used by the chat stream to populate the trace bubble header
once the agent finishes its work.
"""

from __future__ import annotations

import re
from typing import Any

from rowter._agent import config
from rowter._agent.chat_model import ChatModel, ChatModelError
from rowter._agent.types import ModelUsage

from rowter._agent.prompts import SUMMARY_SYSTEM_PROMPT

_QUOTE_CHARS = "\"'“”‘’"
_TITLE_PREFIX_RE = re.compile(r"^\s*(title|summary)\s*[:\-]\s*", re.IGNORECASE)
_REASONING_TRUNCATE = 600
_MAX_CHUNK_TITLES = 5


class ReasoningSummarizer:
    def __init__(self, chat_model: ChatModel) -> None:
        self._chat_model = chat_model

    def summarize(self, trace: list[dict[str, Any]]) -> str | None:
        summary, _usage = self.summarize_with_usage(trace)
        return summary

    def summarize_with_usage(
        self, trace: list[dict[str, Any]]
    ) -> tuple[str | None, ModelUsage | None]:
        rendered = _render_trace_for_prompt(trace)
        if not rendered:
            return None, None
        try:
            response = self._chat_model.complete(
                messages=[
                    {"role": "system", "content": SUMMARY_SYSTEM_PROMPT},
                    {"role": "user", "content": rendered},
                ],
                tools=[],
            )
        except ChatModelError:
            return None, None
        if response.tool_calls:
            return None, response.usage
        return _postprocess(response.content), response.usage


def _render_trace_for_prompt(trace: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for part in trace:
        kind = part.get("type")
        if kind == "reasoning":
            text = (part.get("reasoning") or "").strip()
            if not text:
                continue
            if len(text) > _REASONING_TRUNCATE:
                text = text[:_REASONING_TRUNCATE] + "..."
            lines.append(f"[reasoning] {text}")
        elif kind == "tool-invocation":
            inv = part.get("toolInvocation") or {}
            name = inv.get("toolName") or "tool"
            args = inv.get("args") or {}
            query = args.get("query") or ""
            scope = args.get("scope") or ""
            result = inv.get("result") or {}
            chunks = result.get("chunks") or []
            titles = [c.get("title") or "" for c in chunks[:_MAX_CHUNK_TITLES] if c]
            head = f'[tool: {name}] query="{query}"'
            if scope:
                head += f' scope="{scope}"'
            head += f" -- returned {len(chunks)} chunks"
            if titles:
                head += f" ({', '.join(t for t in titles if t)})"
            lines.append(head)
    return "\n".join(lines)


def _postprocess(raw: str) -> str | None:
    text = (raw or "").strip()
    text = text.strip(_QUOTE_CHARS).strip()
    text = _TITLE_PREFIX_RE.sub("", text)
    text = text.strip(_QUOTE_CHARS).strip()
    text = text.rstrip(".!?,;:")
    if not text:
        return None
    words = text.split()
    if len(words) > config.SUMMARY_WORD_CAP:
        words = words[: config.SUMMARY_WORD_CAP]
    return " ".join(words)
