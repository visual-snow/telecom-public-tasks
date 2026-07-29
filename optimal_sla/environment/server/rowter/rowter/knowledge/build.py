"""Build a draft knowledge base from a folder of markdown, and generate its profile.

The build flow: copy the source `.md` files in (one file = one page; the pages/
folder is the SOURCE OF TRUTH), ingest them into a Chroma index, and generate
the KB's authored identity (`GeneratedKnowledge`). It persists `pages/` +
`chroma_db/` and returns an editable `DraftKnowledgeBase`.

Build does NOT write `manifest.yaml`, `meta.json`, `overview.md`, or `.complete`
— freezing the draft is `commit`'s job (the next task).

The kb_id is a provisional, stable handle derived from the source folder name
(`slugify(src_dir.name)`, deduped). It is set once here and never renamed:
moving a live ChromaDB PersistentClient directory is fragile, so `commit` (which
receives the user-edited display_name) owns final slug/tool-name naming.

Profile generation: enumerates stored chunks, assembles a breadth sample (the
first chunk of up to N distinct source files — which carries the `---` frontmatter
block — plus a few mid-document chunks), asks the chat model to author the KB's
identity as JSON, and parses that into a `GeneratedKnowledge`.

Headless: imports only toolkit + rowter's own knowledge package. No chat/FastAPI.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
from pathlib import Path
from typing import Any, Callable

from rowter._agent.chat_model import ChatModel
from rowter.knowledge import layout
from rowter.knowledge.types import (
    DraftKnowledgeBase,
    GeneratedKnowledge,
    KnowledgeSchema,
    SchemaField,
)
from rowter.prompts import build_knowledge_profile_prompt

_log = logging.getLogger(__name__)


def build_knowledge_base(
    src_dir: str | Path,
    root: str | Path,
    *,
    chat_model: ChatModel,
    embedder,
    on_progress: Callable | None = None,
) -> DraftKnowledgeBase:
    """Ingest src markdown → pages/ + chroma_db/; generate the draft.

    Persists pages + index; returns the (editable) draft. Does NOT write
    manifest/.complete. `on_progress` is threaded straight through to
    `ingest(on_progress=...)` (fires once per file).
    """
    from toolkit import ingest
    from toolkit.stores.chroma import ChromaStore

    src_dir = Path(src_dir)
    root = Path(root)

    md_files = sorted(p for p in src_dir.glob("*.md") if p.is_file())
    if not md_files:
        raise ValueError(
            f"No .md files found in {src_dir}: a knowledge base needs at least "
            "one markdown page."
        )

    kb_id, kb_dir = _reserve_kb_dir(
        _slugify(src_dir.name), layout.knowledge_root(root)
    )

    pages_dir = kb_dir / layout.PAGES_DIRNAME
    pages_dir.mkdir(parents=True, exist_ok=False)
    for md_file in md_files:
        shutil.copy2(md_file, pages_dir / md_file.name)

    chroma_dir = layout.chroma_dir(root, kb_id)
    store = ChromaStore(
        path=str(chroma_dir),
        collection_name=layout.collection_name(kb_id),
        create=True,
    )
    stats = ingest(pages_dir, store=store, embedder=embedder, on_progress=on_progress)

    generated = _generate_or_default(store, chat_model, kb_id=kb_id, src_name=src_dir.name)

    return DraftKnowledgeBase(
        id=kb_id,
        root=root,
        generated=generated,
        page_count=stats.files_processed,
        chunk_count=stats.chunks_stored,
    )


def resume_knowledge_base(
    root: str | Path,
    kb_id: str,
    *,
    chat_model: ChatModel,
    embedder,
    on_progress: Callable | None = None,
) -> DraftKnowledgeBase:
    """Re-enter the Review → save flow for an *incomplete* KB.

    An incomplete KB has ``pages/`` + ``chroma_db/`` on disk but no
    ``.complete`` sentinel (the build was interrupted before ``commit``).
    ``resume`` reopens the existing index (or re-ingests if empty) and
    regenerates the profile, returning a ``DraftKnowledgeBase`` with the
    same shape as ``build_knowledge_base``.

    Does NOT write ``.complete`` — that remains ``commit``'s job.

    Raises:
        ``ValueError``        — invalid/traversal ``kb_id``, already-complete
                                KB, or no ``.md`` pages to work with.
        ``FileNotFoundError`` — ``kb_id`` folder does not exist.
    """
    from toolkit import ingest
    from toolkit.stores.chroma import ChromaStore

    # Import the path-traversal guard from store so it is defined in one place.
    from rowter.knowledge.store import _safe_kb_dir  # noqa: PLC0415

    # Validate kb_id (path traversal, empty, absolute, nested) and confirm
    # the folder exists. _safe_kb_dir raises ValueError or FileNotFoundError.
    kb_dir = _safe_kb_dir(root, kb_id)
    root = Path(root)

    # Guard: already-complete → nothing to resume.
    if (kb_dir / layout.COMPLETE_SENTINEL).is_file():
        raise ValueError(
            f"Knowledge base {kb_id!r} is already complete (.complete sentinel "
            "present); there is nothing to resume."
        )

    # Guard: no pages → cannot resume (delete, don't resume).
    # kb_dir is already validated/resolved by _safe_kb_dir, so join the layout
    # dirnames onto it directly rather than recomputing via layout.pages_dir(
    # root, kb_id) — same target, but this keeps the resolved-path guarantee.
    pages_dir = kb_dir / layout.PAGES_DIRNAME
    md_files = (
        sorted(p for p in pages_dir.glob("*.md") if p.is_file())
        if pages_dir.is_dir()
        else []
    )
    if not md_files:
        raise ValueError(
            f"No .md files found in {pages_dir}: a knowledge base needs at least "
            "one markdown page to resume."
        )

    # Reopen (or create) the existing Chroma index.
    chroma_dir = kb_dir / layout.CHROMA_DIRNAME
    store = ChromaStore(
        path=str(chroma_dir),
        collection_name=layout.collection_name(kb_id),
        create=True,
    )

    # Robustness: if the build died before/during ingest the store is empty.
    # Re-ingest from pages/ so resume never returns a half-indexed KB.
    #
    # A *partially*-ingested index (count > 0 but fewer chunks than the pages
    # would produce) is intentionally reused as-is: this is the "reuse the
    # index" product decision, not an oversight. Re-indexing an already-chunked
    # KB would risk duplicate documents, so we only re-ingest the all-or-nothing
    # empty case. A partial index is rare (ingest writes a file's chunks
    # atomically) and is corrected on the next full rebuild, not on resume.
    if store.count() == 0:
        stats = ingest(
            pages_dir, store=store, embedder=embedder, on_progress=on_progress
        )
        chunk_count = stats.chunks_stored
    else:
        chunk_count = store.count()

    page_count = len(md_files)
    # The original source-directory name is not persisted on disk, so resume
    # reconstructs the profile's default display name from the slug (e.g.
    # "my-notes-2" → "my notes 2"). This is knowingly degraded vs
    # build_knowledge_base's src_dir.name, and is only surfaced when profile
    # generation fails and _generate_or_default falls back to the default.
    src_name = kb_id.replace("-", " ").replace("_", " ").strip() or kb_id

    generated = _generate_or_default(store, chat_model, kb_id=kb_id, src_name=src_name)

    return DraftKnowledgeBase(
        id=kb_id,
        root=root,
        generated=generated,
        page_count=page_count,
        chunk_count=chunk_count,
    )


def _generate_or_default(
    store, chat_model: ChatModel, *, kb_id: str, src_name: str
) -> GeneratedKnowledge:
    """Generate the profile; fall back to a conservative default on failure.

    The index already succeeded by the time we get here, so a model/network
    failure must not lose the build — return a usable default draft instead.
    The failure is logged (with traceback) so it is visible rather than silent;
    threading an SSE error state is the backend phase's job, not build's.
    """
    try:
        return generate_knowledge_profile(store, chat_model)
    except Exception:  # noqa: BLE001 — generation is best-effort; never lose a built index.
        _log.warning(
            "knowledge profile generation failed for %s; using conservative default",
            kb_id,
            exc_info=True,
        )
        return _default_generated(src_name)


def _default_generated(src_name: str) -> GeneratedKnowledge:
    """A minimal conservative profile when generation is unavailable."""
    display_name = src_name.strip() or "Knowledge Base"
    return GeneratedKnowledge(
        display_name=display_name,
        description=f"Knowledge base built from {display_name}.",
        search_description="",
        write_policy=_DEFAULT_WRITE_POLICY,
        schema=KnowledgeSchema(fields=()),
        topics=(),
        entities=(),
    )


def _slugify(name: str) -> str:
    """Lowercase slug matching `^[a-z][a-z0-9-]*$`; total over any input.

    Non-alphanumeric runs collapse to a single hyphen, leading non-letters are
    trimmed so the slug starts with a letter, and degenerate input falls back to
    "kb".
    """
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower())
    slug = slug.strip("-")
    # Ensure it starts with a letter (the §5 charset requires `^[a-z]`).
    slug = re.sub(r"^[^a-z]+", "", slug)
    # "kb" is the fallback for degenerate input (empty / all-non-letter), not a
    # meaningful name — a folder literally named "kb" also slugifies to "kb".
    return slug or "kb"


def _reserve_kb_dir(slug: str, knowledge_dir: Path) -> tuple[str, Path]:
    """Atomically reserve a unique KB directory for ``slug``."""
    knowledge_dir.mkdir(parents=True, exist_ok=True)
    candidate = slug
    n = 2
    while True:
        kb_dir = knowledge_dir / candidate
        try:
            kb_dir.mkdir(exist_ok=False)
            return candidate, kb_dir
        except FileExistsError:
            candidate = f"{slug}-{n}"
            n += 1


# ---------------------------------------------------------------------------
# Profile generation (merged from _generate.py)
# ---------------------------------------------------------------------------

# Conservative fallback when the model is sparse about what to save.
_DEFAULT_WRITE_POLICY = (
    "Save only durable, reusable, factual knowledge worth citing later; "
    "never conversational chatter or speculation."
)

# Per-chunk excerpt budget — keep the sample token-bounded (headings + short
# excerpts only). First chunks carry frontmatter, which we want intact, so they
# get a slightly larger budget than mid-document chunks.
_FIRST_CHUNK_CHARS = 600
_MID_CHUNK_CHARS = 240
_MAX_MID_CHUNKS = 8


def generate_knowledge_profile(
    store,
    chat_model: ChatModel,
    *,
    sample_chunks: int = 40,
) -> GeneratedKnowledge:
    """Author a KB profile from a breadth sample of its stored chunks."""
    sample = _build_sample(store, sample_chunks=sample_chunks)
    messages = build_knowledge_profile_prompt(sample)
    response = chat_model.complete(messages, tools=[])
    data = _parse_profile_json(response.content)
    return _to_generated_knowledge(data)


def _build_sample(store, *, sample_chunks: int) -> str:
    """Assemble a token-bounded breadth sample from stored chunks.

    First chunk (chunk_index 0) of up to N distinct sources — these carry the
    frontmatter block the model infers the schema from — plus a few mid-document
    chunks for topical breadth.

    The breadth set is pulled with `where={"chunk_index": 0}` so it does not
    depend on Chroma's (unspecified) row order: even for a KB larger than the
    limit we reliably get first-chunks, not an arbitrary slice.
    """
    first_chunks: list[Any] = []
    seen_sources: set[str] = set()
    for chunk in store.get(where={"chunk_index": 0}, limit=sample_chunks):
        source = chunk.metadata.get("source", "")
        if source in seen_sources:
            continue
        seen_sources.add(source)
        first_chunks.append(chunk)

    # Mid chunks: a separate small pull, excluding first-chunks, capped low.
    mid_chunks: list[Any] = []
    for chunk in store.get(limit=sample_chunks):
        if chunk.metadata.get("chunk_index") == 0:
            continue
        mid_chunks.append(chunk)
        if len(mid_chunks) >= _MAX_MID_CHUNKS:
            break

    blocks: list[str] = []
    for chunk in first_chunks:
        blocks.append(_format_chunk(chunk, _FIRST_CHUNK_CHARS))
    for chunk in mid_chunks:
        blocks.append(_format_chunk(chunk, _MID_CHUNK_CHARS))
    return "\n\n".join(blocks)


def _format_chunk(chunk, max_chars: int) -> str:
    source = chunk.metadata.get("source", "")
    heading = chunk.metadata.get("heading") or ""
    excerpt = chunk.text[:max_chars]
    header = f"# {source}"
    if heading:
        header += f" — {heading}"
    return f"{header}\n{excerpt}"


def _parse_profile_json(content: str) -> dict[str, Any]:
    """Parse the model's JSON, tolerating ```json fences and empty content."""
    text = _strip_code_fence(content.strip())
    if not text:
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {}
    if not isinstance(data, dict):
        return {}
    return data


def _strip_code_fence(text: str) -> str:
    if not text.startswith("```"):
        return text
    lines = text.splitlines()
    # Drop the opening fence (``` or ```json) and a trailing fence if present.
    lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def _to_generated_knowledge(data: dict[str, Any]) -> GeneratedKnowledge:
    write_policy = data.get("write_policy") or _DEFAULT_WRITE_POLICY
    display_name = data.get("display_name") or ""
    # §6.2's contract list omits "description"; the dataclass requires it. If
    # the model omits it, fall back to a sensible non-empty blurb.
    description = data.get("description") or _fallback_description(display_name)
    return GeneratedKnowledge(
        display_name=display_name,
        description=description,
        search_description=data.get("search_description") or "",
        write_policy=write_policy,
        schema=_parse_schema(data.get("schema")),
        topics=_parse_topics(data.get("topics")),
        entities=_parse_entities(data.get("entities")),
    )


def _fallback_description(display_name: str) -> str:
    if display_name:
        return f"Knowledge base: {display_name}."
    return "A knowledge base built from markdown documents."


def _parse_schema(raw: Any) -> KnowledgeSchema:
    if not isinstance(raw, dict):
        return KnowledgeSchema(fields=())
    fields = raw.get("fields")
    if not isinstance(fields, list):
        return KnowledgeSchema(fields=())
    parsed: list[SchemaField] = []
    for field in fields:
        if not isinstance(field, dict) or "name" not in field:
            continue
        parsed.append(
            SchemaField(
                name=str(field["name"]),
                type=str(field.get("type") or "string"),
                required=_coerce_bool(field.get("required", False)),
            )
        )
    return KnowledgeSchema(fields=tuple(parsed))


def _coerce_bool(value: Any) -> bool:
    """Required only when boolean True or the string "true"/"True".

    Plain bool("false") is True, so coerce string-y values explicitly.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() == "true"
    return False


def _parse_topics(raw: Any) -> tuple[tuple[str, int], ...]:
    if not isinstance(raw, list):
        return ()
    topics: list[tuple[str, int]] = []
    for item in raw:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            continue
        label, count = item
        try:
            count_int = int(count)
        except (TypeError, ValueError):
            # Skip malformed entries (e.g. a non-numeric count) rather than
            # crashing the whole build — consistent with every other parse path.
            continue
        topics.append((str(label), count_int))
    return tuple(topics)


def _parse_entities(raw: Any) -> tuple[str, ...]:
    if not isinstance(raw, list):
        return ()
    return tuple(str(item) for item in raw)
