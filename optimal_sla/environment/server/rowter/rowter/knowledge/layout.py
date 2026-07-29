"""Single source of truth for the KB on-disk contract + page parsing.

Every fact about how a knowledge base lives on disk and how its pages are parsed
is defined HERE, once: the folder layout, the collection name, the five-tool
registry, the slug rule, the frontmatter parser, the authorship stamp, and the
schema-dict shape. Both the headless engine (rowter.knowledge.*) and the agent
tools (rowter._agent.integrations.knowledge_tools) import from this module, so a
fact is never restated in two files — the drift between two such copies was bug #2.

No mutation, no logging, no writes: every function takes values and returns
values, so it reads top-to-bottom and is trivially testable.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

import yaml

# --- On-disk layout: <root>/knowledge/<kb_id>/ has this fixed shape ----------
KNOWLEDGE_DIRNAME = "knowledge"
PAGES_DIRNAME = "pages"
WIKI_DIRNAME = "wiki"
CATEGORIES_DIRNAME = "categories"
CHROMA_DIRNAME = "chroma_db"
QMD_DIRNAME = "qmd"
MANIFEST_FILENAME = "manifest.yaml"
META_FILENAME = "meta.json"
OVERVIEW_FILENAME = "overview.md"
INDEX_FILENAME = "index.md"
CATEGORIES_FILENAME = "categories.json"
LOG_FILENAME = "log.md"
ICON_FILENAME = "icon.svg"
COMPLETE_SENTINEL = ".complete"  # written LAST; its presence == "ready"


def knowledge_root(root: str | Path) -> Path:
    return Path(root) / KNOWLEDGE_DIRNAME


def kb_dir(root: str | Path, kb_id: str) -> Path:
    return knowledge_root(root) / kb_id


def pages_dir(root: str | Path, kb_id: str) -> Path:
    return kb_dir(root, kb_id) / PAGES_DIRNAME


def wiki_dir(root: str | Path, kb_id: str) -> Path:
    return kb_dir(root, kb_id) / WIKI_DIRNAME


def chroma_dir(root: str | Path, kb_id: str) -> Path:
    return kb_dir(root, kb_id) / CHROMA_DIRNAME


def qmd_dir(root: str | Path, kb_id: str) -> Path:
    return kb_dir(root, kb_id) / QMD_DIRNAME


def manifest_path(root: str | Path, kb_id: str) -> Path:
    return kb_dir(root, kb_id) / MANIFEST_FILENAME


def meta_path(root: str | Path, kb_id: str) -> Path:
    return kb_dir(root, kb_id) / META_FILENAME


def overview_path(root: str | Path, kb_id: str) -> Path:
    return kb_dir(root, kb_id) / OVERVIEW_FILENAME


def wiki_index_path(root: str | Path, kb_id: str) -> Path:
    return wiki_dir(root, kb_id) / INDEX_FILENAME


def wiki_log_path(root: str | Path, kb_id: str) -> Path:
    return wiki_dir(root, kb_id) / LOG_FILENAME


def wiki_categories_dir(root: str | Path, kb_id: str) -> Path:
    return wiki_dir(root, kb_id) / CATEGORIES_DIRNAME


def category_index_path(root: str | Path, kb_id: str, category_id: str) -> Path:
    return wiki_categories_dir(root, kb_id) / category_id / INDEX_FILENAME


def categories_json_path(root: str | Path, kb_id: str) -> Path:
    # categories.json sits directly under wiki/, NOT inside categories/.
    return wiki_dir(root, kb_id) / CATEGORIES_FILENAME


def icon_path(root: str | Path, kb_id: str) -> Path:
    return kb_dir(root, kb_id) / ICON_FILENAME


def complete_path(root: str | Path, kb_id: str) -> Path:
    return kb_dir(root, kb_id) / COMPLETE_SENTINEL


# Subpaths stored INSIDE the manifest are relative to the data root, so a KB
# folder stays portable when zipped and dropped into another Rowter.
def pages_subpath(kb_id: str) -> str:
    return f"{KNOWLEDGE_DIRNAME}/{kb_id}/{PAGES_DIRNAME}"


def db_subpath(kb_id: str) -> str:
    return f"{KNOWLEDGE_DIRNAME}/{kb_id}/{CHROMA_DIRNAME}"


def qmd_subpath(kb_id: str) -> str:
    return f"{KNOWLEDGE_DIRNAME}/{kb_id}/{QMD_DIRNAME}"


def wiki_index_subpath(kb_id: str) -> str:
    return f"{KNOWLEDGE_DIRNAME}/{kb_id}/{WIKI_DIRNAME}/{INDEX_FILENAME}"


def wiki_log_subpath(kb_id: str) -> str:
    return f"{KNOWLEDGE_DIRNAME}/{kb_id}/{WIKI_DIRNAME}/{LOG_FILENAME}"


def collection_name(kb_id: str) -> str:
    return f"{kb_id}-kb"


# --- Derived wiki artifact renderers -----------------------------------------
def render_wiki_index(
    *,
    display_name: str,
    description: str,
    search_description: str | None,
    topics: Iterable[tuple[str, int]],
    entities: Iterable[str],
    pages: Iterable[Mapping[str, Any]],
    categories: Iterable[tuple[str, int]] = (),
) -> str:
    """Pure markdown renderer for the generated ``wiki/index.md`` artifact.

    ``categories`` is ``(category_id, page_count)`` pairs; when non-empty a
    ``## Categories`` section is rendered right after ``## Navigation`` with a
    link DOWN to each ``categories/<id>/index.md``. When empty (the default,
    keeping the write-tool refresh caller unchanged) the output is byte-identical
    to the no-categories index, so existing tests and the flat-KB path are safe.
    """
    lines = [
        f"# {display_name}",
        "",
        "## What This Wiki Covers",
        "",
        description,
        "",
        "## When To Search This Wiki",
        "",
        search_description or description,
        "",
        "## Navigation",
        "",
    ]
    sorted_pages = sorted(pages, key=lambda page: str(page["slug"]))
    if sorted_pages:
        for page in sorted_pages:
            slug = str(page["slug"])
            title = str(page.get("title") or slug)
            summary = str(page.get("summary") or "")
            line = f"- [{title}](../pages/{slug}.md)"
            if summary:
                line = f"{line} - {summary}"
            lines.append(line)
    else:
        lines.append("_No pages yet._")

    category_items = tuple(categories)
    if category_items:
        lines.extend(["", "## Categories", ""])
        lines.extend(
            f"- [{category_id}]({CATEGORIES_DIRNAME}/{category_id}/{INDEX_FILENAME}) ({count})"
            for category_id, count in category_items
        )

    lines.extend(["", "## Topics", ""])
    topic_items = tuple(topics)
    if topic_items:
        lines.extend(f"- {topic} ({count})" for topic, count in topic_items)
    else:
        lines.append("_No topics recorded yet._")

    lines.extend(["", "## Key Entities", ""])
    entity_items = tuple(entities)
    if entity_items:
        lines.extend(f"- {entity}" for entity in entity_items)
    else:
        lines.append("_No entities recorded yet._")

    lines.extend(["", "## Gaps / Open Questions", "", "_No gaps recorded yet._"])
    return "\n".join(lines) + "\n"


def render_initial_log(
    *,
    kb_id: str,
    display_name: str,
    page_count: int,
    chunk_count: int,
    writable: bool,
    now_iso: str,
) -> str:
    """Pure markdown renderer for the initial ``wiki/log.md`` artifact."""
    writable_text = str(writable).lower()
    return (
        "# Knowledge Log\n\n"
        f"## {now_iso} - created\n\n"
        f"- knowledge_base: {kb_id}\n"
        f"- display_name: {display_name}\n"
        f"- pages: {page_count}\n"
        f"- chunks: {chunk_count}\n"
        f"- writable: {writable_text}\n"
        f"- initialized_index: {WIKI_DIRNAME}/{INDEX_FILENAME}\n"
        f"- initialized_log: {WIKI_DIRNAME}/{LOG_FILENAME}\n"
    )


def render_write_log_entry(
    *,
    slug: str,
    mode: str,
    source: str,
    category: str | None,
    index_updated: bool,
    search_refreshed: bool,
    reason: str | None,
    now_iso: str,
) -> str:
    """Pure markdown renderer for one appended wiki write audit entry."""
    lines = [
        f"## {now_iso} - wrote page",
        "",
        f"- page: {PAGES_DIRNAME}/{slug}.md",
        f"- mode: {mode}",
        f"- source: {source}",
    ]
    if category:
        lines.append(f"- category: {category}")
    lines.extend([
        f"- index_updated: {str(index_updated).lower()}",
        f"- search_refreshed: {str(search_refreshed).lower()}",
    ])
    if reason:
        lines.append(f"- reason: {reason}")
    return "\n".join(lines) + "\n"


# --- The five-tool registry, declared ONCE -----------------------------------
# Tool names must be valid agent tool names (plugin charset).
TOOL_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")


@dataclass(frozen=True)
class ToolKind:
    """One of the fixed KB tools — its name prefix and impl identity."""

    prefix: str  # "search" -> tool name "search_in_<kb>"
    impl: str  # the registered impl string
    schema_injected: bool  # knowledge_tool_specs injects the schema into its config
    is_write: bool  # gated behind `writable`


KB_TOOLS: tuple[ToolKind, ...] = (
    ToolKind("search", "vector-search", schema_injected=False, is_write=False),
    ToolKind("read_index", "kb-read-index", schema_injected=False, is_write=False),
    ToolKind("list_pages", "kb-list-pages", schema_injected=True, is_write=False),
    ToolKind("read_page", "kb-read-page", schema_injected=False, is_write=False),
    ToolKind("write_page", "kb-write-page", schema_injected=True, is_write=True),
)

KNOWN_IMPLS = frozenset(t.impl for t in KB_TOOLS)
SCHEMA_INJECT_IMPLS = frozenset(t.impl for t in KB_TOOLS if t.schema_injected)
WRITE_IMPL = next(t.impl for t in KB_TOOLS if t.is_write)
# The vector-search tool's impl — its manifest entry carries the search
# description + backend config that repair_wiki re-renders the index from.
SEARCH_IMPL = next(t.impl for t in KB_TOOLS if t.prefix == "search")


KB_ID_SEGMENT_RE = re.compile(r"^[a-z][a-z0-9_-]*$")


def tool_name(prefix: str, kb_id: str) -> str:
    """`<prefix>_in_<kb_id>` with hyphens→underscores; raises if not a valid name."""
    if not KB_ID_SEGMENT_RE.match(kb_id):
        raise ValueError(
            f"kb_id {kb_id!r} must start with a lowercase letter and contain only "
            r"[a-z0-9_-] — it cannot be used as part of a tool name."
        )
    candidate = f"{prefix}_in_{kb_id.replace('-', '_')}"
    if not TOOL_NAME_RE.match(candidate):
        raise ValueError(
            f"Derived tool name {candidate!r} (from kb_id={kb_id!r}) does not "
            r"match ^[a-z][a-z0-9_]*$."
        )
    return candidate


# --- Slug rule + traversal-safe page path ------------------------------------
# A slug is one flat filename stem: starts alnum, then alnum / _ / -. No
# separators or dots, so "..", "a/b", "a.b" are all rejected.
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def is_valid_slug(slug: str) -> bool:
    return bool(SLUG_RE.match(slug))


def page_file(pages: Path, slug: str) -> Path:
    """The confined ``<pages>/<slug>.md``. Assumes a charset-valid slug.

    Raises ValueError if the resolved path escapes ``pages`` (defence in depth;
    the charset already forbids separators). Callers validate the charset with
    ``is_valid_slug`` first — the engine raises on a bad slug, the agent returns
    a tool error.
    """
    candidate = (pages / f"{slug}.md").resolve()
    if candidate.parent != pages.resolve():
        raise ValueError(f"Refusing to access slug {slug!r}: resolves outside {pages}.")
    return candidate


# --- Frontmatter -------------------------------------------------------------
FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)


def read_frontmatter(page_text: str) -> dict:
    """The leading ``---\\n...\\n---\\n`` YAML block as a JSON-safe dict.

    Empty dict when there is no block, the block is not a mapping, or the YAML is
    malformed — a single bad page degrades to empty metadata, never crashes a
    listing. The result is round-tripped through json (``default=str``) so
    YAML-only scalars (``date: 2024-01-01`` → ``datetime.date``) are stringified
    and stay JSON-serializable downstream. THIS is the bug #2 fix, in one place.
    """
    block = FRONTMATTER_RE.match(page_text)
    if block is None:
        return {}
    parsed = _safe_yaml(block.group(1))
    if not isinstance(parsed, dict):
        return {}
    return json.loads(json.dumps(parsed, default=str))


def _safe_yaml(text: str) -> Any:
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError:
        return None


def _first_body_sentence(page_text: str) -> str | None:
    """First non-empty, non-heading line of ``page_text`` (frontmatter stripped).

    Pure on-disk parsing helper kept here next to ``read_frontmatter`` /
    ``FRONTMATTER_RE`` so every wiki-index renderer (commit, repair_wiki, and the
    live write tool) shares ONE definition of the body-sentence summary fallback.
    Truncated to 160 chars; ``None`` when the body is empty or all headings.
    """
    block = FRONTMATTER_RE.match(page_text)
    body = page_text[block.end():] if block else page_text
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        return stripped[:160]
    return None


# Frontmatter keys the write tool stamps to mark Rowter authorship.
AUTHORED_KEY = "rowter_authored"
AUTHORED_AT_KEY = "rowter_authored_at"


def with_authorship(page_text: str, *, now_iso: str) -> str:
    """``page_text`` with the Rowter authorship stamp added to its frontmatter.

    Pure: the caller passes ``now_iso``, so this has no clock and no side
    effects. Returns the text unchanged when there is no ``---`` mapping block
    (reached only when the schema declares no required fields). The two new keys
    append after the existing fields (insertion order), so user fields stay first.
    """
    block = FRONTMATTER_RE.match(page_text)
    if block is None:
        return page_text
    loaded = _safe_yaml(block.group(1))
    if not isinstance(loaded, dict):
        return page_text
    stamped = {**loaded, AUTHORED_KEY: True, AUTHORED_AT_KEY: now_iso}
    new_block = yaml.safe_dump(
        stamped, allow_unicode=True, default_flow_style=False, sort_keys=False
    )
    body = page_text[block.end():]
    return f"---\n{new_block}---\n{body}"


# --- Schema-dict shape: {"fields": [{"name", "type", "required"}, ...]} -------
def normalize_schema(raw: dict | None) -> dict:
    """A schema dict that is ALWAYS ``{"fields": [...]}`` (never None)."""
    if not raw:
        return {"fields": []}
    return raw


def field_names(schema: dict) -> tuple[str, ...]:
    """All declared field names. ``schema`` is our own well-formed dict."""
    return tuple(str(f["name"]) for f in schema["fields"])


def required_field_names(schema: dict) -> tuple[str, ...]:
    """Declared field names marked required."""
    return tuple(str(f["name"]) for f in schema["fields"] if f.get("required"))


# --- Default KB icon (backs the manifest's `icon: ./icon.svg`) ---------------
# Written at commit so a zipped KB folder is never missing its icon. Kept tiny,
# static, currentColor — one definition, here.
DEFAULT_ICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
    'stroke="currentColor" stroke-width="2" stroke-linecap="round" '
    'stroke-linejoin="round">'
    '<path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/>'
    '<path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/>'
    "</svg>\n"
)
