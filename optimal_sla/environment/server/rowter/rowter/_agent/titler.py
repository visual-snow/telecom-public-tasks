"""Short LLM-generated titles for chat sessions.

A `ChatTitler` produces a 2-5 word category title from a chat opener, e.g.
"relationship advice" or "BGP route flap". Reuses the existing `ChatModel`
protocol so any provider works and tests can inject a fake.
"""

from __future__ import annotations

import re

from rowter._agent import config
from rowter._agent.chat_model import ChatModel, ChatModelError
from rowter._agent.types import ModelUsage

from rowter._agent.prompts import TITLE_SYSTEM_PROMPT

_QUOTE_CHARS = "\"'“”‘’"
_TITLE_PREFIX_RE = re.compile(r"^\s*title\s*[:\-]\s*", re.IGNORECASE)
_SENTENCE_BREAK_RE = re.compile(r"[.!?]\s")

# The opener is quoted material to title, never the live user turn — an opener
# that is itself an instruction ("Reply with EXACTLY this markdown...") must
# not be obeyed by the titler model.
_OPENER_TEMPLATE = 'Write a title for this chat opener:\n\n"""\n{opener}\n"""'


class ChatTitler:
    def __init__(self, chat_model: ChatModel) -> None:
        self._chat_model = chat_model

    def title(self, prompt: str) -> str | None:
        title, _usage = self.title_with_usage(prompt)
        return title

    def title_with_usage(self, prompt: str) -> tuple[str | None, ModelUsage | None]:
        cleaned = prompt.strip()
        if not cleaned:
            return None, None
        try:
            response = self._chat_model.complete(
                messages=[
                    {"role": "system", "content": TITLE_SYSTEM_PROMPT},
                    {"role": "user", "content": _OPENER_TEMPLATE.format(opener=cleaned)},
                ],
                tools=[],
            )
        except ChatModelError:
            return None, None
        if response.tool_calls:
            return None, response.usage
        return _postprocess(response.content), response.usage


def _postprocess(raw: str) -> str | None:
    text = (raw or "").strip()
    # Strip quotes FIRST so a wrapped `"Title: Foo"` exposes the prefix.
    text = text.strip(_QUOTE_CHARS).strip()
    text = _TITLE_PREFIX_RE.sub("", text)
    # Strip inner quotes a second time in case the model nested them.
    text = text.strip(_QUOTE_CHARS).strip()
    text = text.rstrip(".!?,;:")
    if not text:
        return None
    if not _looks_like_title(text):
        return None
    words = text.split()
    if len(words) > config.TITLE_WORD_CAP:
        words = words[: config.TITLE_WORD_CAP]
    return " ".join(words)


def _looks_like_title(text: str) -> bool:
    """Reject output that is plainly not a title — echoed markdown tables,
    multi-line output, fragments starting mid-sentence, or multi-sentence
    prose (leaked chain-of-thought). The caller falls back to no title, which
    the UI renders as "Untitled chat"."""
    if "|" in text or "\n" in text:
        return False
    if not text[0].isalnum():
        return False
    return not _SENTENCE_BREAK_RE.search(text)
