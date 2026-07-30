"""Config owned by the retrieval tools (per-package config rule)."""

from __future__ import annotations

# Scope label -> number of chunks. The runtime caps by max_results.
SCOPE_TO_N: dict[str, int] = {"narrow": 2, "focused": 5, "broad": 10}
