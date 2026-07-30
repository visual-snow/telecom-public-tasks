"""Strict-safe JSON Schema subset lint.

Codex rejects several valid-but-exotic constructs (openai/codex#2204):
"integer" types, union/nullable type lists, typeless properties, $ref and
oneOf/anyOf/allOf combinators. Objects must also close with
additionalProperties: false. Every tool schema this server exposes must
pass; the test suite runs the lint over all reflected tools so a future
plugin that would silently break Codex fails CI here instead.
"""

from __future__ import annotations

from typing import Any

_BANNED_KEYS = ("$ref", "oneOf", "anyOf", "allOf")
_ALLOWED_TYPES = frozenset({"object", "array", "string", "number", "boolean"})


class SchemaLintError(ValueError):
    pass


def assert_codex_safe(schema: dict[str, Any], path: str = "$") -> None:
    """Raise SchemaLintError if `schema` uses constructs strict clients reject."""
    if not isinstance(schema, dict):
        raise SchemaLintError(f"{path}: schema must be a JSON object")

    for key in _BANNED_KEYS:
        if key in schema:
            raise SchemaLintError(f"{path}: {key} is not strict-safe")

    declared = schema.get("type")
    if declared is None:
        raise SchemaLintError(f"{path}: missing explicit type")
    if isinstance(declared, list):
        raise SchemaLintError(f"{path}: union type lists are not strict-safe")
    if declared == "integer":
        raise SchemaLintError(f"{path}: use 'number', not 'integer'")
    if declared not in _ALLOWED_TYPES:
        raise SchemaLintError(f"{path}: type {declared!r} is not strict-safe")

    if declared == "object":
        if schema.get("additionalProperties") is not False:
            raise SchemaLintError(f"{path}: object must set additionalProperties: false")
        for name, sub in schema.get("properties", {}).items():
            assert_codex_safe(sub, path=f"{path}.{name}")

    if declared == "array":
        items = schema.get("items")
        if isinstance(items, dict):
            assert_codex_safe(items, path=f"{path}[]")
