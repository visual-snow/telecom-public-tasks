"""Deterministic category compiler for the living wiki.

Pure, like ``layout`` and ``qmd``: it takes page metadata and returns values —
no filesystem, no clock, no LLM. Task 9 wires the result into commit/store and
the rendered ``categories.json``; here we only decide *which pages belong to
which categories* and serialize that decision stably.

The rule is intentionally the simplest thing that works (a solo founder
maintains this): a category id is a **slugified frontmatter signal**. We take
candidate signals from, in priority order, frontmatter ``type``, ``topic``, then
each ``tags`` entry. A page with no usable frontmatter signal falls back to its
meaningful filename words (the slug split on ``-``/``_``, stopwords dropped).
Each signal is slugified deterministically (lowercase, spaces/underscores →
hyphens, non-alphanumerics stripped), so ``"Post Training"`` and ``"post-training"``
both become ``post-training``. No hand-maintained alias table.

A page can land in several categories (one per distinct signal). Within a
category the page slugs are sorted; the categories themselves are sorted by id.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from rowter.knowledge.types import KnowledgePageMeta

# Frontmatter keys that carry a category signal, in priority order. `tags` is a
# list; `type`/`topic` are scalars. Anything else in frontmatter is ignored.
_SIGNAL_KEYS = ("type", "topic", "tags")

# Filename words that carry no topical meaning — dropped before the slug's words
# can become fallback categories. Kept deliberately small.
_STOPWORDS = frozenset({
    "a", "an", "the", "and", "or", "of", "for", "to", "in", "on", "is", "are",
    "all", "you", "your", "with", "from", "by", "vs",
})

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class Category:
    """One category: its id and the page slugs in it, sorted, deduped."""

    id: str
    slugs: tuple[str, ...]


@dataclass(frozen=True)
class CategoryAssignment:
    """The compiled assignment.

    ``by_id`` maps category-id → :class:`Category`, ordered by id (insertion
    order is the sort order), so iterating it or serializing it is deterministic.
    Task 9's renderer reads this directly.
    """

    by_id: dict[str, "Category"]


def assign_categories(pages: Sequence[KnowledgePageMeta]) -> CategoryAssignment:
    """Group ``pages`` into categories by slugified frontmatter signal.

    Pure and deterministic: same input → identical output. See the module
    docstring for the rule. Returns an empty assignment for empty input or for
    pages that yield no meaningful signal.
    """
    members: dict[str, set[str]] = {}
    for page in pages:
        for category_id in _category_ids_for(page):
            members.setdefault(category_id, set()).add(page.slug)

    by_id = {
        category_id: Category(id=category_id, slugs=tuple(sorted(members[category_id])))
        for category_id in sorted(members)
    }
    return CategoryAssignment(by_id=by_id)


def render_categories_json(assignment: CategoryAssignment) -> str:
    """Serialize ``assignment`` to stable JSON (Task 9 writes this to disk).

    Deterministic ordering (categories already sorted by id, slugs sorted),
    ``indent=2``, ``ensure_ascii=False`` so unicode stays readable, and a
    trailing newline. Same assignment → byte-identical string.
    """
    payload = {
        "categories": [
            {"id": category.id, "slugs": list(category.slugs)}
            for category in assignment.by_id.values()
        ]
    }
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def render_category_index(
    *,
    category_id: str,
    display_name: str,
    pages: Sequence[Mapping[str, Any]],
) -> str:
    """Pure markdown for one ``wiki/categories/<id>/index.md`` artifact.

    Each ``pages`` entry carries at least ``slug`` and, optionally, ``title`` /
    ``summary``. The file lives three dirs below the kb root, so it links DOWN to
    a page at ``<kb>/pages/<slug>.md`` via ``../../../pages/<slug>.md`` (``id/`` →
    ``categories/`` → ``wiki/`` → kb-root). Pages are sorted by slug; a back-link
    to the wiki index (``../../index.md``) closes the navigation loop. Same input
    → byte-identical output.
    """
    lines = [
        f"# {display_name}",
        "",
        f"_Category `{category_id}` in this wiki._",
        "",
        "## Pages",
        "",
    ]
    for page in sorted(pages, key=lambda p: str(p["slug"])):
        slug = str(page["slug"])
        title = str(page.get("title") or slug)
        summary = str(page.get("summary") or "")
        line = f"- [{title}](../../../pages/{slug}.md)"
        if summary:
            line = f"{line} - {summary}"
        lines.append(line)

    lines.extend(["", "[Back to wiki index](../../index.md)"])
    return "\n".join(lines) + "\n"


def _category_ids_for(page: KnowledgePageMeta) -> tuple[str, ...]:
    """Distinct category ids for one page, in first-seen order.

    Frontmatter signals win; only when none survives slugification do we fall
    back to the page's meaningful filename words.
    """
    ids = _dedupe(_slugify(signal) for signal in _frontmatter_signals(page.frontmatter))
    if ids:
        return ids
    return _dedupe(_slugify(word) for word in _filename_words(page.slug))


def _frontmatter_signals(frontmatter: dict) -> list[str]:
    """Raw (un-slugified) signal strings from frontmatter, in priority order."""
    signals: list[str] = []
    for key in _SIGNAL_KEYS:
        value = frontmatter.get(key)
        if value is None:
            continue
        if isinstance(value, list):
            signals.extend(str(item) for item in value)
            continue
        signals.append(str(value))
    return signals


def _filename_words(slug: str) -> list[str]:
    """Meaningful words from a slug: split on ``-``/``_``, stopwords dropped."""
    return [word for word in re.split(r"[-_]+", slug) if word and word.lower() not in _STOPWORDS]


def _slugify(signal: str) -> str:
    """Lowercase, collapse non-alphanumerics to single hyphens, strip edges.

    Intentionally returns "" for all-punctuation input (the caller's _dedupe
    drops empty ids). Contrast with build._slugify, which guarantees a
    non-empty, letter-started result for kb_id generation.

    Non-ASCII chars are stripped, not transliterated, so "café" -> "caf".
    Two signals differing only in non-ASCII chars therefore merge into the
    same category id.
    """
    return _NON_ALNUM.sub("-", signal.lower()).strip("-")


def _dedupe(values) -> tuple[str, ...]:
    """First-seen-order dedupe, dropping empties (e.g. all-punctuation signals)."""
    seen: dict[str, None] = {}
    for value in values:
        if value and value not in seen:
            seen[value] = None
    return tuple(seen)
