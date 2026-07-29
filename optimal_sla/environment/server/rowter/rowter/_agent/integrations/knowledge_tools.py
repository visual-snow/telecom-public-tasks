"""Generic READ tools for knowledge bases: read index, list pages, read a page.

Three config-driven impls (design §6.3) that browse the generated wiki index
and open the flat ``*.md`` pages of a knowledge base:

- ``KnowledgeReadIndexTool`` (``kb-read-index``) — return the generated
  ``wiki/index.md`` navigation artifact.
- ``KnowledgeListPagesTool`` (``kb-list-pages``) — list page slugs +
  frontmatter, with an optional filter on a *declared* schema field.
- ``KnowledgeReadPageTool`` (``kb-read-page``) — return one page's full
  markdown by slug.

Both satisfy the rowter ``Tool`` Protocol (``name``, ``description``,
``definition()``, ``call()``) and return a result that mirrors
``VectorSearchResult`` / ``CatalogResult`` so the harness renders their
chunks unchanged: the harness's ``_stream_chunk`` reads ``id``,
``text_excerpt``, ``source``, ``heading``, ``similarity`` and ``metadata``
off each chunk, and ``add_model_usage`` reads ``result.usage``.

Layer purity: this module imports the PURE ``rowter.knowledge.layout`` for
the shared on-disk contract + parsing, the narrow shared KB lock helper, and,
lazily inside the QMD search tool only, the PURE ``rowter.knowledge.qmd``
runner — still nothing heavier (no chat, no FastAPI, no engine lifecycle).
All other imports stay inside ``_agent`` and ``toolkit``.

The pages directory is resolved at construction time from
``config["pages_subpath"]`` (RELATIVE to the data root) via
``ctx.resolve_subpath`` — the same root-relative scheme the runtime uses
for ``db_subpath``. A missing/invalid directory raises
``KnowledgeToolConfigError`` at build time.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from rowter._agent import config
from rowter._agent.chat_model import ToolDefinition
from rowter.knowledge import layout
from rowter.knowledge.locks import kb_mutation_lock
from toolkit.pipeline import reindex_file
from toolkit.stores.errors import VectorStoreError

if TYPE_CHECKING:
    from rowter._agent.integrations._registry import RuntimeContext
    from rowter.tools import ToolSpec


# ---------------------------------------------------------------------------
# Shared result type — mirrors VectorSearchResult / CatalogResult so the
# harness's chunk renderer and usage accounting are happy.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class KnowledgeToolResult:
    ok: bool
    chunks: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
    usage: None = None  # no embedder cost on disk reads


# ---------------------------------------------------------------------------
# Per-KB write lock — serialize concurrent write-tool calls with store-level KB
# mutations such as set_writable/delete_page. Kept as a wrapper for existing
# tests and local call sites; the actual registry lives in rowter.knowledge.
# ---------------------------------------------------------------------------


def _kb_write_lock(key: str):
    path = Path(key).resolve()
    kb_dir = path.parent if path.name == layout.PAGES_DIRNAME else path
    return kb_mutation_lock(kb_dir)


# ---------------------------------------------------------------------------
# Config validation — resolve + check the pages dir at construction time.
# ---------------------------------------------------------------------------


class KnowledgeToolConfigError(ValueError):
    """Raised when a KB tool's configured subpath cannot be used."""


def _resolve_pages_dir(spec: ToolSpec, ctx: RuntimeContext) -> Path:
    pages_dir = ctx.resolve_subpath(spec.config["pages_subpath"])
    if not pages_dir.exists():
        raise KnowledgeToolConfigError(
            f"knowledge pages directory does not exist: {pages_dir}"
        )
    if not pages_dir.is_dir():
        raise KnowledgeToolConfigError(
            f"knowledge pages_subpath is not a directory: {pages_dir}"
        )
    return pages_dir.resolve()


def _resolve_index_path(spec: ToolSpec, ctx: RuntimeContext) -> Path:
    index_subpath = spec.config.get("index_subpath")
    if not isinstance(index_subpath, str) or not index_subpath.strip():
        raise KnowledgeToolConfigError(
            "knowledge read-index tool requires non-empty index_subpath"
        )
    index_path = ctx.resolve_subpath(index_subpath)
    if not index_path.exists():
        raise KnowledgeToolConfigError(
            f"knowledge index file does not exist: {index_path}"
        )
    if not index_path.is_file():
        raise KnowledgeToolConfigError(
            f"knowledge index_subpath is not a file: {index_path}"
        )
    return index_path.resolve()


def _resolve_qmd_index_dir(spec: ToolSpec, ctx: RuntimeContext) -> Path:
    qmd_subpath = spec.config.get("qmd_subpath")
    if not isinstance(qmd_subpath, str) or not qmd_subpath.strip():
        raise KnowledgeToolConfigError(
            "knowledge qmd search tool requires non-empty qmd_subpath"
        )
    # Deliberately does NOT check the qmd/ dir exists (unlike _resolve_pages_dir
    # / _resolve_index_path): the QMD index may legitimately be unbuilt (e.g. CLI
    # absent), so search degrades to ok=False at call time instead of failing
    # tool construction here.
    return ctx.resolve_subpath(qmd_subpath).resolve()


# ---------------------------------------------------------------------------
# Chunk builder — shape matches what the harness's _stream_chunk reads.
# ---------------------------------------------------------------------------


def _make_chunk(*, slug: str, text: str, metadata: dict[str, Any]) -> dict[str, Any]:
    source = f"{slug}.md"
    return {
        "id": source,
        "text_excerpt": text,
        "source": source,
        "heading": None,
        "similarity": 1.0,
        "metadata": {**metadata, "source": source, "slug": slug},
    }


def _excerpt(text: str, max_chars: int) -> str:
    if max_chars < 1:
        return ""
    if len(text) <= max_chars:
        return text
    if max_chars <= 3:
        return text[:max_chars]
    return text[: max_chars - 3].rstrip() + "..."


def _scope_to_n(max_results: int) -> dict[str, int]:
    cap = max(1, int(max_results))
    return {scope: min(count, cap) for scope, count in config.SCOPE_TO_N.items()}


def _resolve_n_results(arguments: dict[str, Any], *, max_results: int) -> int | str:
    # Intentionally scope-only — the QMD/knowledge search surface exposes only
    # ``scope`` (see definition()), unlike rag.py's VectorSearchTool which also
    # honors an explicit n_results override.
    cap = max(1, int(max_results))
    scope = arguments.get("scope")
    if scope not in config.SCOPE_TO_N:
        return f"scope must be one of {sorted(config.SCOPE_TO_N)}"
    return min(config.SCOPE_TO_N[scope], cap)


def _clamp_similarity(score: float) -> float:
    return max(0.0, min(1.0, float(score)))


def _normalize_qmd_source(source: str) -> str:
    if not source.startswith("qmd://"):
        return source
    _, _, rest = source.partition("://")
    _, _, path = rest.partition("/")
    return path or source


def _qmd_heading(metadata: dict[str, Any]) -> str | None:
    heading = metadata.get("heading") or metadata.get("title")
    return str(heading) if heading else None


# ---------------------------------------------------------------------------
# KnowledgeQmdSearchTool (kb-qmd-search)
# ---------------------------------------------------------------------------


class KnowledgeQmdSearchTool:
    """Search a ready knowledge base through its QMD index."""

    def __init__(self, *, name: str, description: str, index_dir: Path) -> None:
        self.name = name
        self.description = description
        self._index_dir = index_dir

    def definition(self, max_results: int = 5) -> ToolDefinition:
        capped_scope = _scope_to_n(max_results)
        return ToolDefinition(
            name=self.name,
            description=self.description,
            parameters={
                "type": "object",
                "additionalProperties": False,
                "required": ["query", "scope"],
                "properties": {
                    "query": {"type": "string", "description": "Search query text."},
                    "scope": {
                        "type": "string",
                        "enum": ["narrow", "focused", "broad"],
                        "description": (
                            "How wide to cast the net: "
                            f"narrow={capped_scope['narrow']}, "
                            f"focused={capped_scope['focused']}, "
                            f"broad={capped_scope['broad']}."
                        ),
                    },
                },
            },
        )

    def call(
        self,
        arguments: dict[str, Any],
        max_results: int,
        max_excerpt_chars: int,
    ) -> KnowledgeToolResult:
        query = str(arguments.get("query", "")).strip()
        if not query:
            return KnowledgeToolResult(ok=False, error="query must be a non-empty string")

        n_results = _resolve_n_results(arguments, max_results=max_results)
        if isinstance(n_results, str):
            return KnowledgeToolResult(ok=False, error=n_results)

        # Lazy, QMD-only imports (mirrors the layer-purity note in the module
        # docstring). subprocess is imported here too — not for direct use but
        # so subprocess.SubprocessError resolves in the except clause below;
        # it is NOT a subclass of OSError in CPython, so it must stay explicit.
        import subprocess  # noqa: PLC0415

        try:
            from rowter.knowledge.qmd import QmdRunner  # noqa: PLC0415

            hits = QmdRunner().search(
                index_dir=self._index_dir,
                query=query,
                limit=n_results,
            )
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            return KnowledgeToolResult(ok=False, error=f"qmd search failed: {exc}")

        chunks: list[dict[str, Any]] = []
        for hit in hits:
            source = _normalize_qmd_source(str(hit.source))
            metadata = dict(hit.metadata)
            chunks.append(
                {
                    "id": hit.doc_id,
                    "text_excerpt": _excerpt(hit.text, max_excerpt_chars),
                    "source": source,
                    "heading": _qmd_heading(metadata),
                    "similarity": _clamp_similarity(hit.score),
                    "metadata": {
                        **metadata,
                        "source": source,
                        "doc_id": hit.doc_id,
                        "qmd_score": hit.score,
                    },
                }
            )
        return KnowledgeToolResult(ok=True, chunks=chunks)


# ---------------------------------------------------------------------------
# KnowledgeReadIndexTool (kb-read-index)
# ---------------------------------------------------------------------------


class KnowledgeReadIndexTool:
    """Return the generated knowledge-base wiki index markdown."""

    def __init__(self, *, name: str, description: str, index_path: Path) -> None:
        self.name = name
        self.description = description
        self._index_path = index_path

    def definition(self, max_results: int = 5) -> ToolDefinition:
        return ToolDefinition(
            name=self.name,
            description=self.description,
            parameters={
                "type": "object",
                "additionalProperties": False,
                "properties": {},
            },
        )

    def call(
        self,
        arguments: dict[str, Any],
        max_results: int,
        max_excerpt_chars: int,
    ) -> KnowledgeToolResult:
        # Re-read on every call so commit/write-side index refreshes appear
        # without rebuilding the runtime.
        try:
            text = self._index_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            return KnowledgeToolResult(
                ok=False,
                error=f"could not read knowledge index {self._index_path}: {exc}",
            )
        source = f"{layout.WIKI_DIRNAME}/{layout.INDEX_FILENAME}"
        return KnowledgeToolResult(
            ok=True,
            chunks=[
                {
                    "id": source,
                    "text_excerpt": text,
                    "source": source,
                    "heading": None,
                    "similarity": 1.0,
                    "metadata": {"source": source},
                    "produces_evidence": False,
                }
            ],
        )


# ---------------------------------------------------------------------------
# KnowledgeReadPageTool (kb-read-page)
# ---------------------------------------------------------------------------


class KnowledgeReadPageTool:
    """Return one knowledge-base page's full markdown by slug."""

    def __init__(self, *, name: str, description: str, pages_dir: Path) -> None:
        self.name = name
        self.description = description
        self._pages_dir = pages_dir

    def definition(self, max_results: int = 5) -> ToolDefinition:
        return ToolDefinition(
            name=self.name,
            description=self.description,
            parameters={
                "type": "object",
                "additionalProperties": False,
                "required": ["slug"],
                "properties": {
                    "slug": {
                        "type": "string",
                        "description": (
                            "Page slug (its filename without .md), e.g. 'ppo'."
                        ),
                    },
                },
            },
        )

    def call(
        self,
        arguments: dict[str, Any],
        max_results: int,
        max_excerpt_chars: int,
    ) -> KnowledgeToolResult:
        slug = str(arguments.get("slug", "")).strip()
        if not slug:
            return KnowledgeToolResult(
                ok=False, error="slug must be a non-empty string"
            )

        if not layout.is_valid_slug(slug):
            return KnowledgeToolResult(
                ok=False,
                error=f"invalid slug {slug!r}: must be a flat page name (no path separators)",
            )
        path = layout.page_file(self._pages_dir, slug)
        if not path.is_file():
            return KnowledgeToolResult(
                ok=False, error=f"no page found for slug {slug!r}"
            )

        # Re-read on every call so live edits (the write tool, ingestion)
        # are picked up without restarting rowter.
        text = path.read_text(encoding="utf-8")
        metadata = layout.read_frontmatter(text)
        chunk = _make_chunk(slug=slug, text=text, metadata=metadata)
        return KnowledgeToolResult(ok=True, chunks=[chunk])


# ---------------------------------------------------------------------------
# KnowledgeListPagesTool (kb-list-pages)
# ---------------------------------------------------------------------------


def _field_matches(frontmatter_value: Any, value: str) -> bool:
    """Whether a frontmatter field value matches the requested filter value.

    List-typed fields (§5 schema's ``tags: list``) match when ``value``
    equals any element (stringified); scalar fields match on exact string
    equality. Compares stringified so YAML-typed values (ints, bools) and
    string filter args line up.
    """
    if isinstance(frontmatter_value, list):
        return value in [str(item) for item in frontmatter_value]
    return str(frontmatter_value) == value


def _summary(slug: str, frontmatter: dict[str, Any]) -> str:
    """A compact one-page summary the agent can read and cite."""
    lines = [f"slug: {slug}"]
    for key, value in frontmatter.items():
        lines.append(f"{key}: {value}")
    return "\n".join(lines)


class KnowledgeListPagesTool:
    """List knowledge-base page slugs + frontmatter, with an optional filter.

    The optional filter (``field`` + ``value``) is honoured only when
    ``field`` is one of the KB's *declared* schema fields. Filtering on an
    undeclared field is an error (it usually signals a model mistake about
    what the KB indexes). When the schema declares no fields the filter is
    not offered and any filter argument is treated as undeclared.
    """

    def __init__(
        self,
        *,
        name: str,
        description: str,
        pages_dir: Path,
        field_names: tuple[str, ...],
    ) -> None:
        self.name = name
        self._pages_dir = pages_dir
        self._field_names = field_names
        if field_names:
            self.description = (
                f"{description}\n\nDeclared filter fields: "
                f"{', '.join(field_names)}."
            )
        else:
            self.description = description

    def definition(self, max_results: int = 5) -> ToolDefinition:
        if self._field_names:
            field_desc = (
                "Optional frontmatter field to filter pages by. Must be one "
                f"of the declared fields: {', '.join(self._field_names)}."
            )
        else:
            field_desc = (
                "Optional frontmatter field to filter pages by. This KB "
                "declares no schema fields, so no filter is available."
            )
        return ToolDefinition(
            name=self.name,
            description=self.description,
            parameters={
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "field": {"type": "string", "description": field_desc},
                    "value": {
                        "type": "string",
                        "description": (
                            "Value to match against `field` (exact match). "
                            "Required when `field` is given."
                        ),
                    },
                },
            },
        )

    def call(
        self,
        arguments: dict[str, Any],
        max_results: int,
        max_excerpt_chars: int,
    ) -> KnowledgeToolResult:
        field_name = str(arguments.get("field", "")).strip() or None
        value = str(arguments.get("value", "")).strip() or None

        if field_name is not None and field_name not in self._field_names:
            return KnowledgeToolResult(
                ok=False,
                error=(
                    f"unknown filter field {field_name!r}; declared fields: "
                    f"{list(self._field_names)}"
                ),
            )

        chunks: list[dict[str, Any]] = []
        for path in sorted(self._pages_dir.glob("*.md")):
            if not path.is_file():
                continue
            slug = path.stem
            frontmatter = layout.read_frontmatter(path.read_text(encoding="utf-8"))
            if field_name is not None and value is not None:
                if not _field_matches(frontmatter.get(field_name), value):
                    continue
            chunks.append(
                _make_chunk(
                    slug=slug,
                    text=_summary(slug, frontmatter),
                    metadata=frontmatter,
                )
            )
        return KnowledgeToolResult(ok=True, chunks=chunks)


# ---------------------------------------------------------------------------
# KnowledgeWritePageTool (kb-write-page) — write half of the compounding loop.
# ---------------------------------------------------------------------------

_WRITE_MODES = ("replace", "append")


def _missing_required_fields(
    frontmatter: dict[str, Any], required: tuple[str, ...]
) -> list[str]:
    """Required field names that are absent or empty in the frontmatter.

    Empty means missing here: a present-but-blank required field (``title: ''``,
    ``title: null``, ``tags: []``) is as good as not having it, and would let a
    half-described page into the KB.
    """
    missing = []
    for name in required:
        value = frontmatter.get(name)
        if value is None or (isinstance(value, (str, list, dict)) and not value):
            missing.append(name)
    return missing


def _wiki_dir_for_pages(pages_dir: Path) -> Path:
    return pages_dir.parent / layout.WIKI_DIRNAME


def _first_heading(page_text: str) -> str | None:
    for line in page_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            heading = stripped[2:].strip()
            if heading:
                return heading
    return None


def _without_frontmatter(page_text: str) -> str:
    match = layout.FRONTMATTER_RE.match(page_text)
    return page_text[match.end():] if match else page_text


def _wiki_page_summary(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    frontmatter = layout.read_frontmatter(text)
    body = _without_frontmatter(text)
    slug = path.stem
    return {
        "slug": slug,
        "title": frontmatter.get("title") or _first_heading(body) or slug,
        "summary": frontmatter.get("summary")
        or frontmatter.get("description")
        or layout._first_body_sentence(text)
        or "",
        "frontmatter": frontmatter,
    }


def _topic_counts(pages: list[dict[str, Any]]) -> list[tuple[str, int]]:
    counts: dict[str, int] = {}
    for page in pages:
        frontmatter = page["frontmatter"]
        for key in ("type", "topic", "category"):
            value = frontmatter.get(key)
            if isinstance(value, str) and value:
                counts[value] = counts.get(value, 0) + 1
        tags = frontmatter.get("tags")
        if isinstance(tags, list):
            for tag in tags:
                text = str(tag)
                if text:
                    counts[text] = counts.get(text, 0) + 1
    return sorted(counts.items())


class KnowledgeWritePageTool:
    """Create or replace a knowledge-base page, then re-embed just that page.

    The write half of the compounding loop (design §6.3): an agent writes a
    page, the tool re-indexes it page-scoped via ``reindex_file`` so a later
    ``search`` in the same turn finds it. Atomicity matters — slug and
    frontmatter are validated BEFORE anything touches disk, so bad input never
    leaves a half-written page or a stale index (§8: "no partial state").
    """

    def __init__(
        self,
        *,
        name: str,
        description: str,
        pages_dir: Path,
        required_fields: tuple[str, ...],
        spec: ToolSpec,
        ctx: RuntimeContext,
    ) -> None:
        self.name = name
        self.description = description
        self._pages_dir = pages_dir
        self._required_fields = required_fields
        self._spec = spec
        self._ctx = ctx

    def definition(self, max_results: int = 5) -> ToolDefinition:
        return ToolDefinition(
            name=self.name,
            description=self.description,
            parameters={
                "type": "object",
                "additionalProperties": False,
                "required": ["slug", "content"],
                "properties": {
                    "slug": {
                        "type": "string",
                        "description": (
                            "Page slug (its filename without .md), e.g. 'ppo'. "
                            "Lowercase letters, digits, '_' and '-' only."
                        ),
                    },
                    "content": {
                        "type": "string",
                        "description": (
                            "Full markdown page including its '---' frontmatter "
                            "block (for replace). For append, the markdown to add "
                            "under the existing page."
                        ),
                    },
                    "mode": {
                        "type": "string",
                        "enum": list(_WRITE_MODES),
                        "description": (
                            "'replace' (default) overwrites the whole page; "
                            "'append' concatenates content under an existing page."
                        ),
                    },
                    "reason": {
                        "type": "string",
                        "description": (
                            "Optional short note on WHY this page was written or "
                            "changed (recorded in the wiki audit log)."
                        ),
                    },
                    "category": {
                        "type": "string",
                        "description": (
                            "Optional category label for this page "
                            "(recorded in the wiki audit log)."
                        ),
                    },
                },
            },
        )

    def call(
        self,
        arguments: dict[str, Any],
        max_results: int,
        max_excerpt_chars: int,
    ) -> KnowledgeToolResult:
        # --- Step 1: validate slug + mode + frontmatter BEFORE any disk write.
        slug = str(arguments.get("slug", "")).strip()
        if not slug:
            return KnowledgeToolResult(
                ok=False, error="slug must be a non-empty string"
            )

        content = arguments.get("content")
        if not isinstance(content, str) or not content.strip():
            return KnowledgeToolResult(
                ok=False, error="content must be a non-empty string"
            )

        mode = str(arguments.get("mode", "replace")).strip() or "replace"
        reason_raw = arguments.get("reason")
        reason = (
            str(reason_raw).strip()
            if isinstance(reason_raw, str) and reason_raw.strip()
            else None
        )
        category_raw = arguments.get("category")
        category = (
            str(category_raw).strip()
            if isinstance(category_raw, str) and category_raw.strip()
            else None
        )
        if mode not in _WRITE_MODES:
            return KnowledgeToolResult(
                ok=False,
                error=f"mode must be one of {list(_WRITE_MODES)}, got {mode!r}",
            )

        if not layout.is_valid_slug(slug):
            return KnowledgeToolResult(
                ok=False,
                error=(
                    f"invalid slug {slug!r}: must be a flat page name "
                    "(no path separators)"
                ),
            )
        path = layout.page_file(self._pages_dir, slug)
        source_key = f"{slug}.md"

        # Serialize the mutating section per-KB: acquired AFTER the cheap pure
        # validation above and held across the append read-modify-write, the file
        # write, the page-scoped reindex, and the wiki-artifact refresh, so two
        # concurrent writes to this KB can't interleave and lose an update. The
        # lock is released here (the `with` exit) before _make_chunk/return.
        #
        # threading.Lock (not asyncio.Lock) is correct here: the harness invokes
        # tool.call() inside its synchronous stream() generator (rowter/_agent/
        # harness.py), NOT on an event loop — an async server runs that generator
        # in a threadpool. A blocking threading.Lock serializes concurrent writes
        # to the same KB by blocking a worker thread, never the event loop.
        # (An asyncio.Lock would be wrong: call() is sync.)
        with _kb_write_lock(str(self._pages_dir.resolve())):
            if mode == "append" and not path.is_file():
                return KnowledgeToolResult(
                    ok=False,
                    error=f"cannot append: no existing page for slug {slug!r}",
                )

            # The page that will exist on disk after this write, so frontmatter
            # validation runs against the final page (not just the new fragment).
            if mode == "append":
                existing = path.read_text(encoding="utf-8")
                new_text = f"{existing.rstrip()}\n\n{content.lstrip()}"
            else:
                new_text = content

            frontmatter = layout.read_frontmatter(new_text)
            missing = _missing_required_fields(frontmatter, self._required_fields)
            if missing:
                return KnowledgeToolResult(
                    ok=False,
                    error=(
                        f"page is missing required frontmatter field(s): {missing}. "
                        "Nothing was written."
                    ),
                )

            # --- Step 2: stamp Rowter authorship and write to disk.
            # The stamp is injected AFTER validation so a rejected page never
            # gets a partial/wrong stamp; it is injected BEFORE the write so
            # the file-on-disk, the re-embedded chunks, and the confirmation
            # all reflect the final content. The clock lives HERE (the impure tool
            # boundary), not inside layout.with_authorship — keeping that stamp pure
            # and deterministic to test. Do not collapse this into a no-arg call.
            now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            new_text = layout.with_authorship(new_text, now_iso=now_iso)
            path.write_text(new_text, encoding="utf-8")

            # --- Step 3: re-embed page-scoped. reindex_file is atomic (reads +
            # embeds before deleting), so a failure leaves the index intact; the
            # page file (source of truth) stays valid markdown either way. Catch
            # the two operational boundaries (rowter CLAUDE.md "typed exceptions"):
            # embedder network/IO (OSError — requests.RequestException subclasses
            # it) and store ops (VectorStoreError, a RuntimeError subclass).
            # ValueError/KeyError guard against malformed embedder output. Tool.call
            # is invoked unwrapped by the harness, so an escape here crashes the
            # turn AFTER the file is written — exactly the partial state §8 forbids.
            store = self._ctx.store_for(self._spec)
            embedder = self._ctx.embedder_for(self._spec)
            try:
                reindex_file(path, store, embedder, source_key=source_key)
            except (OSError, VectorStoreError, ValueError, KeyError) as exc:
                return KnowledgeToolResult(
                    ok=False,
                    error=(
                        f"wrote {source_key} but re-indexing failed: {exc}. "
                        "The page is saved; retry to re-index it."
                    ),
                )

            try:
                self._refresh_wiki_index()
                self._append_wiki_log(
                    slug=slug,
                    mode=mode,
                    now_iso=now_iso,
                    reason=reason,
                    category=category,
                )
            except (OSError, UnicodeDecodeError) as exc:
                return KnowledgeToolResult(
                    ok=False,
                    error=(
                        f"wrote and re-indexed {source_key} but wiki artifact "
                        f"refresh failed: {exc}"
                    ),
                )

        # --- Step 4: confirmation result so the write is visible (the pill in
        # §6.6 reuses tool-call rendering; slug/mode ride in metadata for it).
        chunk = _make_chunk(
            slug=slug,
            text=f"Wrote {source_key} (mode={mode}).",
            metadata={"mode": mode},
        )
        return KnowledgeToolResult(ok=True, chunks=[chunk])

    def _append_wiki_log(
        self,
        *,
        slug: str,
        mode: str,
        now_iso: str,
        reason: str | None = None,
        category: str | None = None,
    ) -> None:
        wiki_dir = _wiki_dir_for_pages(self._pages_dir)
        wiki_dir.mkdir(parents=True, exist_ok=True)
        log_path = wiki_dir / layout.LOG_FILENAME
        entry = layout.render_write_log_entry(
            slug=slug,
            mode=mode,
            source="write_tool",
            category=category,
            index_updated=True,
            # search_refreshed=True reflects that this write re-indexed the page
            # into the KB's vector store (reindex_file above). NOTE: for a
            # QMD-backed KB the live write path does NOT rebuild the QMD
            # full-text index — that is refreshed by commit()/repair_wiki(). The
            # write tool's own spec config does not carry the search backend, so
            # this is reported uniformly here.
            search_refreshed=True,
            reason=reason,
            now_iso=now_iso,
        )
        if log_path.exists():
            text = log_path.read_text(encoding="utf-8")
            if text and not text.endswith("\n"):
                text += "\n"
            if text and not text.endswith("\n\n"):
                text += "\n"
        else:
            text = "# Knowledge Log\n\n"
        log_path.write_text(f"{text}{entry}", encoding="utf-8")

    def _refresh_wiki_index(self) -> None:
        wiki_dir = _wiki_dir_for_pages(self._pages_dir)
        wiki_dir.mkdir(parents=True, exist_ok=True)
        pages = [
            _wiki_page_summary(path)
            for path in sorted(self._pages_dir.glob("*.md"))
            if path.is_file()
        ]
        # Commit-time topic/entity inference is not available at this runtime
        # tool boundary, so live refresh derives lightweight navigation metadata
        # from the current page frontmatter instead.
        # Category artifacts are likewise NOT regenerated on live writes: any
        # wiki/categories/ + categories.json and the index's Categories section
        # are produced/refreshed by commit()/repair_wiki() and persist on disk
        # between live writes (hence categories=() below).
        index_text = layout.render_wiki_index(
            display_name=self._spec.label or self._pages_dir.parent.name,
            description=self._spec.description,
            search_description=self._spec.description,
            topics=_topic_counts(pages),
            entities=(),
            pages=pages,
        )
        (wiki_dir / layout.INDEX_FILENAME).write_text(index_text, encoding="utf-8")


# ---------------------------------------------------------------------------
# Factories — built from spec.config + ctx, same shape as the other impls.
# ---------------------------------------------------------------------------


def build_kb_read_page_tool(
    spec: ToolSpec, ctx: RuntimeContext
) -> KnowledgeReadPageTool:
    return KnowledgeReadPageTool(
        name=spec.name,
        description=spec.description,
        pages_dir=_resolve_pages_dir(spec, ctx),
    )


def build_kb_qmd_search_tool(
    spec: ToolSpec, ctx: RuntimeContext
) -> KnowledgeQmdSearchTool:
    return KnowledgeQmdSearchTool(
        name=spec.name,
        description=spec.description,
        index_dir=_resolve_qmd_index_dir(spec, ctx),
    )


def build_kb_read_index_tool(
    spec: ToolSpec, ctx: RuntimeContext
) -> KnowledgeReadIndexTool:
    return KnowledgeReadIndexTool(
        name=spec.name,
        description=spec.description,
        index_path=_resolve_index_path(spec, ctx),
    )


def build_kb_list_pages_tool(
    spec: ToolSpec, ctx: RuntimeContext
) -> KnowledgeListPagesTool:
    return KnowledgeListPagesTool(
        name=spec.name,
        description=spec.description,
        pages_dir=_resolve_pages_dir(spec, ctx),
        field_names=layout.field_names(spec.config["schema"]),
    )


def build_kb_write_page_tool(
    spec: ToolSpec, ctx: RuntimeContext
) -> KnowledgeWritePageTool:
    return KnowledgeWritePageTool(
        name=spec.name,
        description=spec.description,
        pages_dir=_resolve_pages_dir(spec, ctx),
        required_fields=layout.required_field_names(spec.config["schema"]),
        spec=spec,
        ctx=ctx,
    )


__all__ = [
    "KnowledgeToolResult",
    "KnowledgeToolConfigError",
    "KnowledgeQmdSearchTool",
    "KnowledgeReadIndexTool",
    "KnowledgeReadPageTool",
    "KnowledgeListPagesTool",
    "KnowledgeWritePageTool",
    "build_kb_qmd_search_tool",
    "build_kb_read_index_tool",
    "build_kb_read_page_tool",
    "build_kb_list_pages_tool",
    "build_kb_write_page_tool",
]
