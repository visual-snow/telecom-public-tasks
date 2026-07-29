"""Turn ready knowledge bases into Rowter ToolSpecs (design §6.2).

`knowledge_tool_specs(root)` scans `<root>/knowledge/*/` for ready wikis
(those with a `.complete` sentinel), loads each, and emits ToolSpecs:

- Always: search_* (vector-search by default, or kb-qmd-search when the KB's
          search config sets ``search_backend: qmd``), read_index_*
          (kb-read-index), list_pages_* (kb-list-pages), read_page_* (kb-read-page)
- Only if `manifest.writable` is True: write_page_* (kb-write-page)

Schema is injected into the list_pages and write_page configs so the
downstream impls can read `config["schema"]` generically without knowing
the specific wiki. search, read_index, and read_page configs pass through unchanged.

Relative subpaths (db_subpath, index_subpath, pages_subpath) are preserved
as-is so the runtime can resolve them against the data root at call time.

Layer purity: imports only rowter.tools, rowter.knowledge.*  and toolkit.
No chat / FastAPI.
"""

from __future__ import annotations

from pathlib import Path

from rowter.knowledge import layout
from rowter.knowledge.store import list as _list_kbs
from rowter.knowledge.store import load as _load_kb
from rowter.tools import ToolSpec


def knowledge_tool_specs(root: str | Path) -> tuple[ToolSpec, ...]:
    """Scan ready wikis under ``<root>/knowledge/`` and return their ToolSpecs.

    For each ready KB (state == "ready"):
      - Always emits 4 READ tools: a search tool (vector-search by default, or
        kb-qmd-search when the KB's search config sets ``search_backend: qmd``),
        kb-read-index, kb-list-pages, kb-read-page.
      - Emits the WRITE tool (kb-write-page) only if ``manifest.writable`` is True.
      - Injects the wiki's schema (normalized to ``{"fields": [...]}``, never
        None) into the list_pages and write_page tool configs so impls stay
        generic.
      - Passes search, read_index, and read_page configs through unchanged.
      - ``plugin`` is set to ``manifest.name`` for traceability.

    Specs are ordered: KB ids sorted lexicographically, then manifest tool order
    within each KB. Incomplete or orphan dirs are silently skipped.

    Args:
        root: The data root (KBs live at ``<root>/knowledge/<kb_id>/``).

    Returns:
        A ``tuple[ToolSpec, ...]`` — empty when there are no ready KBs or
        when ``<root>/knowledge/`` does not exist.
    """
    root = Path(root)
    metas = _list_kbs(root)

    specs: list[ToolSpec] = []
    for meta in metas:
        if meta.state != "ready":
            continue
        kb = _load_kb(root, meta.id)
        # Always a well-formed {"fields": [...]} dict (never None) so downstream
        # kb-list-pages / kb-write-page impls can rely on config["schema"]["fields"].
        schema = layout.normalize_schema(kb.manifest.schema)
        for entry in kb.manifest.tools:
            if entry.impl == layout.WRITE_IMPL and not kb.manifest.writable:
                continue
            config = dict(entry.config)
            if entry.impl in layout.SCHEMA_INJECT_IMPLS:
                config["schema"] = schema
            impl = entry.impl
            if entry.impl == "vector-search" and config.get("search_backend") == "qmd":
                impl = "kb-qmd-search"
            specs.append(
                ToolSpec(
                    name=entry.name,
                    impl=impl,
                    label=entry.label,
                    description=entry.description,
                    config=config,
                    plugin=kb.manifest.name,
                )
            )

    return tuple(specs)
