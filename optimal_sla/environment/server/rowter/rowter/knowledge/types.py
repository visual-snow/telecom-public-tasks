"""Dataclasses for a generated knowledge-base profile.

These describe the *identity* Rowter authors for a knowledge base: its name,
when to search it, what is worth saving, the inferred page (frontmatter)
schema, and a topics/entities overview. All frozen — a profile is a value.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

    from toolkit import PluginManifest


@dataclass(frozen=True)
class SchemaField:
    """One inferred frontmatter field."""

    name: str
    type: str
    required: bool = False


@dataclass(frozen=True)
class KnowledgeSchema:
    """The inferred page schema — the frontmatter fields across KB pages."""

    fields: tuple[SchemaField, ...]


@dataclass(frozen=True)
class GeneratedKnowledge:
    """A knowledge base's authored identity, generated from sampled content."""

    display_name: str
    description: str  # short human blurb for the KB row ("142 md files on RL…")
    search_description: str  # "when to search me" — the search tool's routing text
    write_policy: str  # "what's worth saving here" — the autonomous-write guard
    schema: KnowledgeSchema  # inferred frontmatter fields
    topics: tuple[tuple[str, int], ...]  # (label, count)
    entities: tuple[str, ...]


@dataclass(frozen=True)
class KnowledgeMeta:
    """A committed KB's at-a-glance row — mirrors the on-disk `meta.json`.

    `list()` returns these for both ready and incomplete KBs; `state` is set
    from disk (`"ready"` when `.complete` is present, else `"incomplete"`).
    Orphan dirs with no `meta.json` yield a minimal meta (counts 0, state
    `"incomplete"`).
    """

    id: str
    display_name: str
    pages: int
    chunks: int
    writable: bool
    state: str  # "ready" | "incomplete"
    created_at: str | None
    tool_names: tuple[str, ...]


@dataclass(frozen=True)
class KnowledgePageMeta:
    """Lightweight descriptor for one page inside a committed knowledge base.

    ``list_pages`` returns a tuple of these — slug (the filename stem) and the
    parsed YAML frontmatter dict.  Authorship rides in that frontmatter: pages
    the agent writes via the write tool carry ``rowter_authored: true`` and a
    ``rowter_authored_at`` ISO-8601 string; human/original pages lack those
    fields and are treated as not Rowter-authored.
    """

    slug: str
    frontmatter: dict


@dataclass(frozen=True)
class RepairReport:
    """What ``repair_wiki`` regenerated for one KB's derived wiki artifacts.

    Each flag records whether that artifact was (re)built from durable on-disk
    sources (``pages/``, ``manifest.yaml``, ``meta.json``). ``search_refreshed``
    is ``True`` only for qmd-backed KBs whose index repair rebuilds; the chroma
    index is durable, so chroma repairs leave ``search_refreshed`` ``False``.
    """

    id: str
    index_rebuilt: bool
    log_exists: bool
    categories_rebuilt: bool
    search_refreshed: bool


@dataclass(frozen=True)
class KnowledgeBase:
    """A fully committed, loaded knowledge base — the value `load()` returns.

    Carries what `knowledge_tool_specs` (Task 7) and tests need: identity, the
    parsed `PluginManifest` (tools + writable + raw schema dict), the typed
    `schema`, page/chunk counts, the rendered overview, and the on-disk
    location (kb dir + root-relative subpaths for pages/ and chroma_db/).
    """

    id: str
    display_name: str
    description: str
    manifest: "PluginManifest"
    schema: KnowledgeSchema
    page_count: int
    chunk_count: int
    overview: str
    kb_dir: "Path"
    pages_subpath: str  # relative to the data root (portability)
    db_subpath: str  # relative to the data root (portability)


@dataclass(frozen=True)
class DraftKnowledgeBase:
    """An ingested-but-not-committed knowledge base, ready for review/edit.

    Carries what the review screen and `commit` need: the provisional id (folder
    handle), the data root, the editable generated profile, and the page/chunk
    counts. The on-disk dir is `layout.kb_dir(root, id)` — not a method here.
    """

    id: str
    root: "Path"
    generated: GeneratedKnowledge
    page_count: int
    chunk_count: int
