"""Tools exposed to the RAG agent.

The class is a *primitive*: callers supply the name, description, store,
and embedder. The agent owns a list of these. The toolkit appends scope
guidance to whatever description the caller writes so callers do not have
to repeat the narrow / focused / broad language.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from rowter._agent import config
from rowter._agent.chat_model import ToolDefinition
from rowter._agent.types import ModelUsage
from toolkit.pipeline import search
from toolkit.types import Embedder, VectorStore

if TYPE_CHECKING:
    from rowter._agent.integrations._registry import RuntimeContext
    from rowter.tools import ToolSpec

_SCOPE_TO_N: dict[str, int] = config.SCOPE_TO_N
_NAME_RE = re.compile(r"^[A-Za-z0-9_]+$")


@dataclass(frozen=True)
class VectorSearchResult:
    ok: bool
    chunks: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
    usage: ModelUsage | None = None


class VectorSearchTool:
    def __init__(
        self,
        *,
        name: str,
        description: str,
        store: VectorStore,
        embedder: Embedder,
    ) -> None:
        if not name or not _NAME_RE.match(name):
            raise ValueError(
                f"tool name must be a non-empty identifier (A-Za-z0-9_), got {name!r}"
            )
        if not description.strip():
            raise ValueError("tool description must be non-empty")
        self.name = name
        self.description = description
        self._store = store
        self._embedder = embedder

    def definition(self, max_results: int = 5) -> ToolDefinition:
        capped_scope = _scope_to_n(max_results)
        return ToolDefinition(
            name=self.name,
            description=self.description + "\n\n" + _scope_help(capped_scope),
            parameters={
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "query": {"type": "string", "description": "Search query text."},
                    "scope": {
                        "type": "string",
                        "enum": ["narrow", "focused", "broad"],
                        "description": (
                            "How wide to cast the net. Choose by what the question demands:\n"
                            f"- narrow ({capped_scope['narrow']} chunks): one specific fact - "
                            "definition of a single term, value of a single flag.\n"
                            f"- focused ({capped_scope['focused']} chunks): bounded topic - "
                            "how one feature works, comparing two options.\n"
                            f"- broad ({capped_scope['broad']} chunks): exploratory or "
                            "multi-aspect - overviews, surveys, open-ended explanations."
                        ),
                    },
                },
                "required": ["query", "scope"],
            },
        )

    def call(
        self,
        arguments: dict[str, Any],
        max_results: int,
        max_excerpt_chars: int,
    ) -> VectorSearchResult:
        query = str(arguments.get("query", "")).strip()
        if not query:
            return VectorSearchResult(ok=False, error="query must be a non-empty string")
        n_results = _resolve_n_results(arguments, max_results=max_results)
        if isinstance(n_results, str):
            return VectorSearchResult(ok=False, error=n_results)

        chunks = []
        for result in search(query=query, store=self._store, embedder=self._embedder, n_results=n_results):
            chunks.append(
                {
                    "id": result.doc_id,
                    "text_excerpt": _excerpt(result.text, max_excerpt_chars),
                    "source": _resolve_source(result.doc_id, result.metadata),
                    "heading": result.metadata.get("heading") or None,
                    "similarity": max(0.0, min(1.0, 1.0 - result.distance)),
                    "metadata": result.metadata,
                }
            )
        return VectorSearchResult(
            ok=True,
            chunks=chunks,
            usage=_embedding_usage_from_embedder(self._embedder),
        )


def build_vector_search_tool(spec: ToolSpec, ctx: RuntimeContext) -> VectorSearchTool:
    return VectorSearchTool(
        name=spec.name,
        description=spec.description,
        store=ctx.store_for(spec),
        embedder=ctx.embedder_for(spec),
    )


def _scope_to_n(max_results: int) -> dict[str, int]:
    cap = max(1, int(max_results))
    return {scope: min(count, cap) for scope, count in _SCOPE_TO_N.items()}


def _scope_help(capped_scope: dict[str, int]) -> str:
    return (
        "Choose `scope` based on what the question demands. The model picks "
        "the label; the runtime caps the actual chunk count "
        f"({capped_scope['narrow']}/{capped_scope['focused']}/{capped_scope['broad']} "
        "for narrow/focused/broad)."
    )


def _resolve_n_results(arguments: dict[str, Any], *, max_results: int) -> int | str:
    cap = max(1, int(max_results))
    explicit = arguments.get("n_results")
    if explicit is not None:
        if isinstance(explicit, bool) or not isinstance(explicit, int):
            return "n_results must be an integer"
        if explicit < 1 or explicit > cap:
            return f"n_results must be between 1 and {cap}"
        return explicit

    scope = arguments.get("scope")
    if scope not in _SCOPE_TO_N:
        return f"scope must be one of {sorted(_SCOPE_TO_N)}"
    return min(_SCOPE_TO_N[scope], cap)


def _resolve_source(doc_id: str, metadata: dict[str, Any]) -> str:
    explicit = metadata.get("source")
    if explicit:
        return str(explicit)
    title = metadata.get("title")
    if title:
        return str(title)
    head, _, _ = doc_id.partition("::")
    return head or doc_id


def _excerpt(text: str, max_chars: int) -> str:
    if max_chars < 1:
        return ""
    if len(text) <= max_chars:
        return text
    if max_chars <= 3:
        return text[:max_chars]
    return text[: max_chars - 3].rstrip() + "..."


def _embedding_usage_from_embedder(embedder: Embedder) -> ModelUsage | None:
    raw = getattr(embedder, "last_usage", None)
    if not isinstance(raw, dict):
        return None
    total_tokens = raw.get("total_tokens")
    if not isinstance(total_tokens, int) or isinstance(total_tokens, bool):
        prompt_tokens = raw.get("prompt_tokens")
        total_tokens = prompt_tokens if isinstance(prompt_tokens, int) else None
    cost = raw.get("cost")
    if isinstance(cost, bool) or not isinstance(cost, int | float):
        cost = None
    if total_tokens is None and cost is None:
        return None
    return ModelUsage(
        total_tokens=total_tokens,
        cost=float(cost) if cost is not None else None,
        embedding_tokens=total_tokens,
        embedding_cost=float(cost) if cost is not None else None,
    )
