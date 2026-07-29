from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class ToolDefinitionSnapshot:
    name: str
    description: str
    parameters: dict[str, Any]
    corpus: str
    db_path: str
    collection: str


@dataclass(frozen=True)
class RowterTrace:
    run_id: str
    rowter_version: str
    profile: str
    model: str
    prompt_id: str
    enabled_tools: list[str]
    tool_definitions_hash: str
    budgets: dict[str, Any]
    events: list[dict[str, Any]] = field(default_factory=list)
    citations: list[dict[str, Any]] = field(default_factory=list)
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    grounded: bool = True
    usage: dict[str, Any] | None = None
    timings: dict[str, Any] = field(default_factory=dict)


def hash_tool_definitions(snapshots: list[ToolDefinitionSnapshot]) -> str:
    payload = [asdict(snapshot) for snapshot in snapshots]
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
