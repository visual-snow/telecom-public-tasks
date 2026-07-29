"""Headless knowledge-base engine for Rowter.

Phase 1 capability: build a KB from markdown, answer cited questions, and let
Rowter write pages — with no server/UI. This package is the public facade; the
implementation lives in clearly-named submodules: `layout` (the single source of
truth for the on-disk contract + page parsing), `build` (build/resume/generate),
`store` (commit/list/load/delete + page CRUD), `specs` (ToolSpecs), and `types`
(the dataclasses). Every fact about how a KB lives on disk is stated once, in
`layout`, and imported from there — never restated.

Layer purity: imports only toolkit and rowter's own prompts/types. No chat or
FastAPI imports.
"""

from __future__ import annotations

from rowter.knowledge.build import (
    build_knowledge_base,
    generate_knowledge_profile,
    resume_knowledge_base,
)
from rowter.knowledge.store import (
    commit,
    delete,
    delete_page,
    list,
    list_pages,
    load,
    read_page,
    repair_wiki,
    set_writable,
)
from rowter.knowledge.specs import knowledge_tool_specs
from rowter.knowledge.types import (
    DraftKnowledgeBase,
    GeneratedKnowledge,
    KnowledgeBase,
    KnowledgeMeta,
    KnowledgePageMeta,
    KnowledgeSchema,
    RepairReport,
    SchemaField,
)

__all__ = [
    "DraftKnowledgeBase",
    "GeneratedKnowledge",
    "KnowledgeBase",
    "KnowledgeMeta",
    "KnowledgePageMeta",
    "KnowledgeSchema",
    "RepairReport",
    "SchemaField",
    "build_knowledge_base",
    "resume_knowledge_base",
    "commit",
    "delete",
    "delete_page",
    "generate_knowledge_profile",
    "knowledge_tool_specs",
    "list",
    "list_pages",
    "load",
    "read_page",
    "repair_wiki",
    "set_writable",
]
