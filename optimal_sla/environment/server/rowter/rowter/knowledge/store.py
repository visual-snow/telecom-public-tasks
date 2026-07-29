"""Persistence lifecycle for knowledge bases — commit / list / load / delete.

`commit` freezes an edited draft into a *self-describing* folder, then writes a
`.complete` sentinel LAST so a fresh process can tell a finished KB from an
interrupted one. The readers (`list` / `load`) round-trip that on-disk format
without any in-memory state from the build/commit step. `delete` removes a KB,
confined strictly under `<root>/knowledge/`.

On-disk layout (design §5), under `<root>/knowledge/<kb_id>/`:

    pages/        — source-of-truth markdown (written by build; commit leaves it)
    chroma_db/    — the search index           (written by build; commit leaves it)
    manifest.yaml — self-describing: 5 tools + top-level schema + writable
    overview.md   — rendered from topics + entities
    meta.json     — at-a-glance row; pages/chunks derived from disk
    wiki/         — generated index.md + log.md for human navigation
    .complete     — sentinel, written LAST

Subpaths inside the manifest/KnowledgeBase are RELATIVE to the data root, so a
KB folder is portable.

Headless: imports only toolkit (`load_manifest`, `ChromaStore`), yaml/json, and
this package's own types. No chat/FastAPI, no PluginRegistry.
"""

from __future__ import annotations

import builtins
import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import yaml

from rowter.knowledge import layout
from rowter.knowledge.locks import kb_mutation_lock
from rowter.knowledge.types import (
    KnowledgeBase,
    KnowledgeMeta,
    KnowledgePageMeta,
    KnowledgeSchema,
    RepairReport,
    SchemaField,
)

_INDEX_DESCRIPTION = "Open the wiki navigation index."
_LIST_DESCRIPTION = "Browse pages, optionally filtered by schema fields."
_READ_DESCRIPTION = "Open a single page whole, by slug."


def _atomic_write_text(path: Path, text: str, *, encoding: str = "utf-8") -> None:
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
        text=True,
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding=encoding) as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    finally:
        tmp_path.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# commit (B3)
# ---------------------------------------------------------------------------


def commit(
    kb_id: str,
    root: str | Path,
    *,
    display_name: str,
    description: str,
    search_description: str,
    write_policy: str,
    schema: KnowledgeSchema,
    writable: bool,
    topics: tuple[tuple[str, int], ...],
    entities: tuple[str, ...],
    search_backend: str = "chroma",
) -> None:
    """Freeze an edited draft into a self-describing, ready-marked folder.

    Writes ``manifest.yaml`` (5 tools), ``overview.md``, ``meta.json``, wiki
    artifacts, then the ``.complete`` sentinel LAST. ``pages/`` and
    ``chroma_db/`` (already written by build) are NOT touched.
    ``pages``/``chunks`` counts are derived from disk, not passed in.
    ``topics``/``entities`` are un-editable carry-through from the draft, used
    only to render ``overview.md`` and ``wiki/index.md``.

    After this returns, a fresh process can ``load(root, kb_id)``.
    """
    root = Path(root)
    kb_dir = layout.kb_dir(root, kb_id)
    if not kb_dir.is_dir():
        raise FileNotFoundError(
            f"Cannot commit {kb_id!r}: {kb_dir} does not exist. "
            "build_knowledge_base must run before commit."
        )
    if search_backend not in {"chroma", "qmd"}:
        raise ValueError(
            f"Unsupported search_backend {search_backend!r}; expected 'chroma' or 'qmd'."
        )
    layout.complete_path(root, kb_id).unlink(missing_ok=True)

    tools = _build_tools(
        kb_id,
        display_name=display_name,
        search_description=search_description,
        write_policy=write_policy,
        search_backend=search_backend,
    )
    tool_names = tuple(t["name"] for t in tools)
    collection = layout.collection_name(kb_id)

    manifest = {
        "schema_version": 1,
        "name": kb_id,
        "display_name": display_name,
        "description": description,
        "icon": "./icon.svg",
        "source": None,
        "writable": bool(writable),
        "schema": _schema_to_dict(schema),
        "tools": tools,
    }

    page_count = _count_pages(layout.pages_dir(root, kb_id))
    chunk_count = _count_chunks(layout.chroma_dir(root, kb_id), collection)
    created_at = datetime.now(timezone.utc).isoformat()

    meta = {
        "id": kb_id,
        "display_name": display_name,
        "pages": page_count,
        "chunks": chunk_count,
        "writable": bool(writable),
        "state": "ready",
        "created_at": created_at,
        "tool_names": builtins.list(tool_names),
        # Durable topics/entities so repair_wiki can re-render wiki/index.md
        # without re-running profile inference. _read_meta ignores extra keys.
        "topics": [[label, count] for label, count in topics],
        "entities": builtins.list(entities),
    }

    overview = _render_overview(topics, entities)
    page_summaries = _wiki_page_summaries(layout.pages_dir(root, kb_id))
    wiki_log = layout.render_initial_log(
        kb_id=kb_id,
        display_name=display_name,
        page_count=page_count,
        chunk_count=chunk_count,
        writable=bool(writable),
        now_iso=created_at,
    )

    # Default icon backing the manifest's `icon: ./icon.svg`; only written when
    # absent so a hand-supplied icon is preserved across re-commits.
    icon = layout.icon_path(root, kb_id)
    if not icon.exists():
        icon.write_text(layout.DEFAULT_ICON_SVG)

    # Write describing artifacts first; the sentinel LAST so that a
    # process interrupted mid-commit leaves an "incomplete" folder.
    layout.manifest_path(root, kb_id).write_text(
        yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True)
    )
    layout.overview_path(root, kb_id).write_text(overview)
    layout.meta_path(root, kb_id).write_text(json.dumps(meta, indent=2))
    wiki = layout.wiki_dir(root, kb_id)
    wiki.mkdir(parents=True, exist_ok=True)
    layout.wiki_log_path(root, kb_id).write_text(wiki_log, encoding="utf-8")

    # Derived category artifacts (after log.md, before the index that links them
    # and before the QMD build that should index them). Returns () when grouping
    # is flat (≤1 category), so the index shows no Categories section.
    category_links = _write_category_artifacts(
        root, kb_id, page_summaries=page_summaries
    )
    wiki_index = layout.render_wiki_index(
        display_name=display_name,
        description=description,
        search_description=search_description,
        topics=topics,
        entities=entities,
        pages=page_summaries,
        categories=category_links,
    )
    layout.wiki_index_path(root, kb_id).write_text(wiki_index, encoding="utf-8")
    if search_backend == "qmd":
        from rowter.knowledge.qmd import QmdRunner  # noqa: PLC0415

        # Index the KB markdown broadly for now so QMD can see pages, wiki
        # navigation, and derived markdown; this can narrow later if needed.
        QmdRunner().build(
            content_dir=layout.kb_dir(root, kb_id),
            index_dir=layout.qmd_dir(root, kb_id),
        )
    layout.complete_path(root, kb_id).write_text("")


def _build_tools(
    kb_id: str,
    *,
    display_name: str,
    search_description: str,
    write_policy: str,
    search_backend: str,
) -> builtins.list[dict]:
    """The tool entries, names + configs derived from layout.KB_TOOLS."""
    collection = layout.collection_name(kb_id)
    pages_sub = layout.pages_subpath(kb_id)
    db_sub = layout.db_subpath(kb_id)
    index_sub = layout.wiki_index_subpath(kb_id)
    search_config = {"collection": collection, "db_subpath": db_sub}
    if search_backend == "qmd":
        search_config.update(
            {
                "search_backend": "qmd",
                "qmd_subpath": layout.qmd_subpath(kb_id),
                "content_subpath": pages_sub,
                "index_subpath": index_sub,
            }
        )

    descriptions = {
        "vector-search": search_description,
        "kb-read-index": _INDEX_DESCRIPTION,
        "kb-list-pages": _LIST_DESCRIPTION,
        "kb-read-page": _READ_DESCRIPTION,
        "kb-write-page": write_policy,
    }
    configs = {
        "vector-search": search_config,
        "kb-read-index": {"index_subpath": index_sub},
        "kb-list-pages": {"pages_subpath": pages_sub},
        "kb-read-page": {"pages_subpath": pages_sub},
        "kb-write-page": {
            "pages_subpath": pages_sub,
            "collection": collection,
            "db_subpath": db_sub,
        },
    }
    return [
        {
            "name": layout.tool_name(kind.prefix, kb_id),
            "impl": kind.impl,
            "label": display_name,
            "description": descriptions[kind.impl],
            "config": configs[kind.impl],
        }
        for kind in layout.KB_TOOLS
    ]


def _schema_to_dict(schema: KnowledgeSchema) -> dict:
    """The §5 top-level schema shape: ``{fields: [{name, type, required}, ...]}``."""
    return {
        "fields": [
            {"name": f.name, "type": f.type, "required": f.required}
            for f in schema.fields
        ]
    }


def _render_overview(
    topics: tuple[tuple[str, int], ...], entities: tuple[str, ...]
) -> str:
    """A simple, deterministic markdown overview from topics + entities."""
    lines = ["# Overview", "", "## Index of topics", ""]
    if topics:
        for label, count in topics:
            lines.append(f"- {label} ({count})")
    else:
        lines.append("_No topics inferred._")
    lines += ["", "## Key entities", ""]
    if entities:
        for entity in entities:
            lines.append(f"- {entity}")
    else:
        lines.append("_No entities inferred._")
    lines.append("")
    return "\n".join(lines)


def _wiki_page_summaries(pages_dir: Path) -> tuple[dict, ...]:
    """Minimal page metadata for the generated ``wiki/index.md`` artifact.

    Each dict carries ``slug``/``title``/``summary`` for navigation rendering
    PLUS the parsed ``frontmatter`` so the same single read backs both the index
    listing and the category assignment (which keys off frontmatter signals).
    """
    if not pages_dir.is_dir():
        return ()

    pages = []
    for page in sorted(pages_dir.glob("*.md"), key=lambda p: p.stem):
        if not page.is_file():
            continue
        text = page.read_text(encoding="utf-8")
        frontmatter = layout.read_frontmatter(text)
        body = _without_frontmatter(text)
        slug = page.stem
        pages.append(
            {
                "slug": slug,
                "title": frontmatter.get("title") or _first_heading(body) or slug,
                # 3-level summary fallback, identical to the live write tool's
                # _wiki_page_summary, so commit/repair_wiki/live-write render the
                # same navigation lines (layout._first_body_sentence is the SoT).
                "summary": frontmatter.get("summary")
                or frontmatter.get("description")
                or layout._first_body_sentence(text)
                or "",
                "frontmatter": frontmatter,
            }
        )
    return tuple(pages)


def _write_category_artifacts(
    root: Path,
    kb_id: str,
    *,
    page_summaries: tuple[dict, ...],
) -> tuple[tuple[str, int], ...]:
    """Render derived category artifacts; return ``(id, count)`` for the index.

    Category files are DERIVED from page frontmatter — they never live in
    ``pages/``. Categories are created only when deterministic grouping yields
    MORE THAN ONE category; otherwise the KB stays flat (no ``categories/`` dir,
    no ``categories.json``) and this returns ``()`` so ``render_wiki_index``
    shows no Categories section. Task 10's ``repair_wiki`` reuses this helper.

    Stale derived artifacts are PRUNED first, so both a re-commit that drops from
    multi-category to flat (or removes a category id) and ``repair_wiki`` start
    from a clean slate. A fresh commit has nothing to prune, so its behavior is
    unchanged.
    """
    from rowter.knowledge.categories import (  # noqa: PLC0415
        assign_categories,
        render_categories_json,
        render_category_index,
    )

    # Prune stale derived category artifacts before regenerating.
    shutil.rmtree(layout.wiki_categories_dir(root, kb_id), ignore_errors=True)
    layout.categories_json_path(root, kb_id).unlink(missing_ok=True)

    metas = tuple(
        KnowledgePageMeta(slug=p["slug"], frontmatter=p["frontmatter"])
        for p in page_summaries
    )
    assignment = assign_categories(metas)
    if len(assignment.by_id) <= 1:
        return ()

    summary_by_slug = {p["slug"]: p for p in page_summaries}
    layout.categories_json_path(root, kb_id).write_text(
        render_categories_json(assignment), encoding="utf-8"
    )
    for category in assignment.by_id.values():
        index_path = layout.category_index_path(root, kb_id, category.id)
        index_path.parent.mkdir(parents=True, exist_ok=True)
        index_path.write_text(
            render_category_index(
                category_id=category.id,
                display_name=category.id.replace("-", " ").title(),
                pages=[summary_by_slug[slug] for slug in category.slugs],
            ),
            encoding="utf-8",
        )

    return tuple(
        (category.id, len(category.slugs)) for category in assignment.by_id.values()
    )


def _without_frontmatter(page_text: str) -> str:
    block = layout.FRONTMATTER_RE.match(page_text)
    if block is None:
        return page_text
    return page_text[block.end():]


def _first_heading(page_text: str) -> str | None:
    for line in page_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip() or None
    return None


def _count_pages(pages_dir: Path) -> int:
    """Count of ``.md`` files in ``pages/`` (the source of truth)."""
    if not pages_dir.is_dir():
        return 0
    return sum(1 for p in pages_dir.glob("*.md") if p.is_file())


def _count_chunks(chroma_dir: Path, collection: str) -> int:
    """Chunk count from the persisted index (read-only open)."""
    from toolkit.stores.chroma import ChromaStore

    store = ChromaStore(
        path=str(chroma_dir), collection_name=collection, create=False
    )
    return store.count()


# ---------------------------------------------------------------------------
# repair_wiki (Task 10)
# ---------------------------------------------------------------------------


def repair_wiki(root: str | Path, kb_id: str) -> RepairReport:
    """Regenerate a committed KB's derived wiki artifacts from durable sources.

    Recovers ``wiki/index.md``, ``wiki/categories/`` + ``categories.json``, and
    (if missing) ``wiki/log.md`` after deletion/corruption — WITHOUT mutating the
    durable state. ``pages/``, ``chroma_db/``, ``manifest.yaml``, ``meta.json``,
    and ``.complete`` are read but never written. The derived index is re-rendered
    from: ``manifest.yaml`` (display_name/description + the search tool's
    description/backend), ``meta.json`` (persisted topics/entities + counts), and
    the current ``pages/`` (page summaries + category assignment).

    An existing ``wiki/log.md`` is left intact (audit history is durable); only a
    MISSING log is recreated. For a qmd-backed KB the QMD index is rebuilt and
    ``search_refreshed`` is ``True``; chroma indexes are durable and untouched,
    so ``search_refreshed`` is ``False`` there.
    """
    kb_dir = _safe_kb_dir(root, kb_id)
    if not (kb_dir / layout.COMPLETE_SENTINEL).is_file():
        raise ValueError(
            f"Knowledge base {kb_id!r} is incomplete (no .complete sentinel); "
            "repair_wiki is only for committed KBs."
        )
    root = Path(root)

    manifest_path = layout.manifest_path(root, kb_id)
    if not manifest_path.is_file():
        raise FileNotFoundError(
            f"Knowledge base {kb_id!r}: manifest.yaml not found at {manifest_path}."
        )
    try:
        manifest = yaml.safe_load(manifest_path.read_text())
    except yaml.YAMLError as exc:
        raise ValueError(
            f"Knowledge base {kb_id!r}: manifest.yaml is corrupt: {exc}"
        ) from exc
    display_name = manifest["display_name"]
    description = manifest["description"]
    search_tool = next(
        t for t in manifest["tools"] if t["impl"] == layout.SEARCH_IMPL
    )
    search_description = search_tool["description"]
    search_backend = search_tool["config"].get("search_backend", "chroma")

    meta_path = layout.meta_path(root, kb_id)
    if not meta_path.is_file():
        raise FileNotFoundError(
            f"Knowledge base {kb_id!r}: meta.json not found at {meta_path}."
        )
    try:
        meta = json.loads(meta_path.read_text())
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Knowledge base {kb_id!r}: meta.json is corrupt: {exc}"
        ) from exc
    # topics persisted as [label, count] pairs; default () for pre-Task-10 KBs.
    topics = tuple((label, count) for label, count in meta.get("topics", ()))
    entities = tuple(meta.get("entities", ()))

    page_summaries = _wiki_page_summaries(layout.pages_dir(root, kb_id))

    # Ensure wiki/ exists before writing ANY artifact (categories.json,
    # index.md, log.md): a KB committed before the living-wiki feature has no
    # wiki/ dir yet, and _write_category_artifacts writes into it first.
    wiki = layout.wiki_dir(root, kb_id)
    wiki.mkdir(parents=True, exist_ok=True)

    # Prune-then-regenerate categories (helper prunes stale artifacts first).
    category_links = _write_category_artifacts(
        root, kb_id, page_summaries=page_summaries
    )

    wiki_index = layout.render_wiki_index(
        display_name=display_name,
        description=description,
        search_description=search_description,
        topics=topics,
        entities=entities,
        pages=page_summaries,
        categories=category_links,
    )
    layout.wiki_index_path(root, kb_id).write_text(wiki_index, encoding="utf-8")

    log_path = layout.wiki_log_path(root, kb_id)
    if not log_path.is_file():
        log_path.write_text(
            layout.render_initial_log(
                kb_id=kb_id,
                display_name=display_name,
                page_count=meta["pages"],
                chunk_count=meta["chunks"],
                writable=bool(meta["writable"]),
                now_iso=meta.get("created_at") or "",
            ),
            encoding="utf-8",
        )

    search_refreshed = False
    if search_backend == "qmd":
        from rowter.knowledge.qmd import QmdRunner  # noqa: PLC0415

        QmdRunner().build(
            content_dir=layout.kb_dir(root, kb_id),
            index_dir=layout.qmd_dir(root, kb_id),
        )
        search_refreshed = True

    return RepairReport(
        id=kb_id,
        index_rebuilt=True,
        log_exists=True,
        categories_rebuilt=bool(category_links),
        search_refreshed=search_refreshed,
    )


# ---------------------------------------------------------------------------
# list (B4)
# ---------------------------------------------------------------------------


def list(root: str | Path) -> tuple[KnowledgeMeta, ...]:  # noqa: A001
    """Every KB folder under ``<root>/knowledge/`` — ready and incomplete.

    For each dir: if ``meta.json`` is present, parse it; ``state`` is set from
    disk (``"ready"`` iff ``.complete`` exists, else ``"incomplete"``). A dir
    with no ``meta.json`` (interrupted build) yields a minimal incomplete meta.
    Ordered by id for determinism.
    """
    knowledge_dir = layout.knowledge_root(root)
    if not knowledge_dir.is_dir():
        return ()

    metas = [
        _read_meta(kb_dir)
        for kb_dir in sorted(knowledge_dir.iterdir(), key=lambda p: p.name)
        if kb_dir.is_dir()
    ]
    return tuple(metas)


def _read_meta(kb_dir: Path) -> KnowledgeMeta:
    """Parse one KB dir into a KnowledgeMeta; state reflects ``.complete``.

    A missing OR corrupt/truncated ``meta.json`` (e.g. a process killed
    mid-write) must NOT crash the whole listing — it falls back to the same
    minimal incomplete row as an orphan dir, so every healthy KB still lists
    and the broken one surfaces as "incomplete" (resume/delete) per §8.
    """
    state = "ready" if (kb_dir / layout.COMPLETE_SENTINEL).is_file() else "incomplete"
    meta_path = kb_dir / layout.META_FILENAME

    if not meta_path.is_file():
        return _orphan_meta(kb_dir)

    try:
        raw = json.loads(meta_path.read_text())
        return KnowledgeMeta(
            id=raw["id"],
            display_name=raw["display_name"],
            pages=raw["pages"],
            chunks=raw["chunks"],
            writable=raw["writable"],
            state=state,  # derived from disk, not trusted from meta.json
            created_at=raw.get("created_at"),
            tool_names=tuple(raw.get("tool_names", ())),
        )
    except (json.JSONDecodeError, KeyError, ValueError, TypeError):
        # Corrupt/truncated meta.json — degrade to an incomplete row.
        return _orphan_meta(kb_dir)


def _orphan_meta(kb_dir: Path) -> KnowledgeMeta:
    """The minimal incomplete row for a dir with no usable ``meta.json``."""
    return KnowledgeMeta(
        id=kb_dir.name,
        display_name=kb_dir.name,
        pages=0,
        chunks=0,
        writable=False,
        state="incomplete",
        created_at=None,
        tool_names=(),
    )


# ---------------------------------------------------------------------------
# load (B4)
# ---------------------------------------------------------------------------


def load(root: str | Path, kb_id: str) -> KnowledgeBase:
    """Load a fully committed KB folder into a frozen ``KnowledgeBase``.

    Refuses (raises) if ``.complete`` is absent — load is for committed KBs.
    Parses ``manifest.yaml`` via ``toolkit.load_manifest`` (validating impls),
    reconstructs the typed schema from the manifest's raw schema dict, and reads
    the page/chunk counts + overview from ``meta.json`` / ``overview.md``.
    """
    from toolkit import load_manifest

    root = Path(root)
    kb_dir = layout.kb_dir(root, kb_id)
    if not kb_dir.is_dir():
        raise FileNotFoundError(f"Knowledge base {kb_id!r} not found at {kb_dir}.")
    if not layout.complete_path(root, kb_id).is_file():
        raise ValueError(
            f"Knowledge base {kb_id!r} is incomplete (no .complete sentinel); "
            "load is only for committed KBs."
        )

    manifest = load_manifest(layout.manifest_path(root, kb_id), known_impls=layout.KNOWN_IMPLS)
    meta = json.loads(layout.meta_path(root, kb_id).read_text())
    overview = layout.overview_path(root, kb_id).read_text()

    return KnowledgeBase(
        id=kb_id,
        display_name=manifest.display_name,
        description=manifest.description,
        manifest=manifest,
        schema=_schema_from_dict(manifest.schema),
        page_count=meta["pages"],
        chunk_count=meta["chunks"],
        overview=overview,
        kb_dir=kb_dir,
        pages_subpath=layout.pages_subpath(kb_id),
        db_subpath=layout.db_subpath(kb_id),
    )


def _schema_from_dict(raw: dict | None) -> KnowledgeSchema:
    """Rebuild the typed ``KnowledgeSchema`` from the manifest's raw dict."""
    if not raw:
        return KnowledgeSchema(fields=())
    return KnowledgeSchema(
        fields=tuple(
            SchemaField(
                name=f["name"],
                type=f["type"],
                required=bool(f.get("required", False)),
            )
            for f in raw.get("fields", ())
        )
    )


# ---------------------------------------------------------------------------
# delete (B4)
# ---------------------------------------------------------------------------


def _safe_kb_dir(root: str | Path, kb_id: str) -> Path:
    """Validate ``kb_id`` and return its resolved ``<root>/knowledge/<kb_id>/``.

    The single source of truth for the path-traversal guard shared by ``delete``
    and ``set_writable``: rejects any id that is not a single, plain folder name
    and confirms the resolved target stays directly under ``knowledge/``.

    Raises ``ValueError`` for an invalid/escaping id, ``FileNotFoundError`` if
    the (valid) target dir does not exist.
    """
    knowledge_dir = layout.knowledge_root(root).resolve()

    # Reject any id that is not a single, plain folder name.
    if (
        kb_id in ("", ".", "..")
        or "/" in kb_id
        or "\\" in kb_id
        or Path(kb_id).is_absolute()
    ):
        raise ValueError(f"Invalid knowledge-base id: {kb_id!r}")

    target = (knowledge_dir / kb_id).resolve()
    # Defence in depth: the resolved target must stay directly under knowledge/.
    if target.parent != knowledge_dir:
        raise ValueError(
            f"Refusing to access {kb_id!r}: resolves outside {knowledge_dir}."
        )
    if not target.is_dir():
        raise FileNotFoundError(f"Knowledge base {kb_id!r} not found at {target}.")

    return target


def delete(root: str | Path, kb_id: str) -> None:
    """Remove ``<root>/knowledge/<kb_id>/``, confined under ``knowledge/``.

    The id is validated so no path-traversal (``..``, absolute, nested) escapes
    the knowledge dir; a missing dir raises a clear error.
    """
    target = _safe_kb_dir(root, kb_id)
    shutil.rmtree(target)


# ---------------------------------------------------------------------------
# set_writable (B7)
# ---------------------------------------------------------------------------


def set_writable(root: str | Path, kb_id: str, writable: bool) -> None:
    """Flip a committed KB's ``writable`` flag in manifest.yaml + meta.json.

    Toggles "Rowter can edit". The write_page tool entry is always present in the
    manifest; ``writable`` gates whether ``knowledge_tool_specs`` exposes it — so
    this is a surgical flag flip, not a re-commit. Validates kb_id against path
    traversal and requires a committed KB (.complete present).
    """
    kb_dir = _safe_kb_dir(root, kb_id)
    if not (kb_dir / layout.COMPLETE_SENTINEL).is_file():
        raise ValueError(
            f"Knowledge base {kb_id!r} is incomplete (no .complete sentinel); "
            "set_writable is only for committed KBs."
        )

    with kb_mutation_lock(kb_dir):
        manifest_path = kb_dir / layout.MANIFEST_FILENAME
        manifest = yaml.safe_load(manifest_path.read_text())
        manifest["writable"] = bool(writable)
        _atomic_write_text(
            manifest_path,
            yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True),
        )

        meta_path = kb_dir / layout.META_FILENAME
        meta = json.loads(meta_path.read_text())
        meta["writable"] = bool(writable)
        _atomic_write_text(meta_path, json.dumps(meta, indent=2))


# ---------------------------------------------------------------------------
# Page-level primitives (Plan 3, Task 4)
# ---------------------------------------------------------------------------


def list_pages(root: str | Path, kb_id: str) -> tuple[KnowledgePageMeta, ...]:
    """Every ``*.md`` page in a committed KB's ``pages/`` dir, sorted by slug.

    Each entry carries the ``slug`` (filename stem) and its parsed YAML
    frontmatter.  Returns an empty tuple when the KB has no pages.  Raises
    ``ValueError`` for an invalid ``kb_id`` or ``FileNotFoundError`` when
    the KB does not exist.

    Authorship surfaces through the frontmatter: pages the agent writes via
    the write tool carry ``rowter_authored: true`` and a
    ``rowter_authored_at`` ISO-8601 string, so callers can detect Rowter
    authorship here. Human/original pages lack those fields and are treated as
    not Rowter-authored.
    """
    kb_dir = _safe_kb_dir(root, kb_id)
    pages_dir = kb_dir / layout.PAGES_DIRNAME
    if not pages_dir.is_dir():
        return ()

    result = []
    for path in sorted(pages_dir.glob("*.md")):
        if not path.is_file():
            continue
        slug = path.stem
        frontmatter = layout.read_frontmatter(path.read_text(encoding="utf-8"))
        result.append(KnowledgePageMeta(slug=slug, frontmatter=frontmatter))
    return tuple(result)


def read_page(root: str | Path, kb_id: str, slug: str) -> str:
    """Return the full markdown of ``<kb_id>/pages/<slug>.md``.

    Raises:
        ``ValueError``        — invalid ``kb_id`` or ``slug``.
        ``FileNotFoundError`` — KB or page does not exist.
    """
    kb_dir = _safe_kb_dir(root, kb_id)
    pages_dir = kb_dir / layout.PAGES_DIRNAME
    if not layout.is_valid_slug(slug):
        raise ValueError(
            f"Invalid page slug {slug!r}: must match ^[a-z0-9][a-z0-9_-]*$."
        )
    path = layout.page_file(pages_dir, slug)
    if not path.is_file():
        raise FileNotFoundError(
            f"Page {slug!r} not found in knowledge base {kb_id!r}."
        )
    return path.read_text(encoding="utf-8")


def delete_page(root: str | Path, kb_id: str, slug: str) -> None:
    """Delete ``<kb_id>/pages/<slug>.md`` and remove its chunks from the index.

    The index store is OPENED before the file is unlinked, so a corrupt/partial
    index (``chroma_db/`` present but the ``{kb_id}-kb`` collection missing) is
    caught while the KB is still fully intact — the file is not deleted and the
    caller gets a ``VectorStoreOpenError`` rather than a half-deleted KB (§8: no
    partial state). After the file delete, the SAME open store removes the
    page's chunks and reports the post-delete chunk count for ``meta.json``, so
    the listing stays accurate without re-opening a second store.

    Only operates on committed KBs (``.complete`` present), mirroring
    ``set_writable``/``load`` — it must not mutate a mid-build KB.

    Raises:
        ``ValueError``           — invalid ``kb_id``/``slug``, or incomplete KB.
        ``FileNotFoundError``    — KB or page does not exist.
        ``VectorStoreOpenError`` — ``chroma_db/`` exists but is unopenable.
    """
    kb_dir = _safe_kb_dir(root, kb_id)
    if not (kb_dir / layout.COMPLETE_SENTINEL).is_file():
        raise ValueError(
            f"Knowledge base {kb_id!r} is incomplete (no .complete sentinel); "
            "delete_page is only for committed KBs."
        )

    if not layout.is_valid_slug(slug):
        raise ValueError(
            f"Invalid page slug {slug!r}: must match ^[a-z0-9][a-z0-9_-]*$."
        )
    with kb_mutation_lock(kb_dir):
        pages_dir = kb_dir / layout.PAGES_DIRNAME
        path = layout.page_file(pages_dir, slug)
        if not path.is_file():
            raise FileNotFoundError(
                f"Page {slug!r} not found in knowledge base {kb_id!r}."
            )

        # Open the index FIRST so an unopenable store leaves the KB untouched.
        # A legitimately-missing index (no chroma_db/) means chunks=0 and no store.
        collection = layout.collection_name(kb_id)
        chroma_dir = layout.chroma_dir(root, kb_id)
        store = None
        if chroma_dir.is_dir():
            from toolkit.stores.chroma import ChromaStore  # noqa: PLC0415

            # An open failure (e.g. missing collection) raises here, BEFORE unlink.
            store = ChromaStore(
                path=str(chroma_dir), collection_name=collection, create=False
            )

        # Index is openable (or absent) — now mutate. Delete the source file first
        # (source of truth), then drop its chunks via the already-open store.
        path.unlink()
        if store is not None:
            store.delete(where={"source": f"{slug}.md"})

        # Rewrite meta.json counts so list() stays accurate. Reuse the open store's
        # post-delete .count() rather than opening a second store.
        meta_path = kb_dir / layout.META_FILENAME
        if meta_path.is_file():
            meta = json.loads(meta_path.read_text())
            meta["pages"] = _count_pages(pages_dir)
            meta["chunks"] = store.count() if store is not None else 0
            _atomic_write_text(meta_path, json.dumps(meta, indent=2))
