"""Single source of truth for defaults, paths, model names, and env-var names.

Stdlib-only by design. `pipeline.py` and `types.py` can import this file
without violating the backend-isolation rule in CLAUDE.md (config carries
no concrete backend code, only literal values).

Read this file first if you are trying to understand the project. Everything
that varies between dev, eval, and prod is named here. Touch a constant here,
not the call sites.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Vector store defaults (used by `toolkit ingest/search/info`)
# ---------------------------------------------------------------------------
DEFAULT_DB_PATH: str = "./chroma_db"
DEFAULT_COLLECTION: str = "documents"

# ---------------------------------------------------------------------------
# Model defaults
# ---------------------------------------------------------------------------
DEFAULT_EMBEDDING_MODEL: str = "openai/text-embedding-3-small"

# ---------------------------------------------------------------------------
# OpenRouter HTTP wiring — embedding side only.
# Chat wiring (OPENROUTER_CHAT_URL, CHAT_TIMEOUT_S) lives in agent/config.py.
# ---------------------------------------------------------------------------
OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
OPENROUTER_KEYS_URL: str = "https://openrouter.ai/keys"
EMBEDDING_TIMEOUT_S: float = 30.0

# ---------------------------------------------------------------------------
# Env-var NAMES — the strings only. Each runtime lookup (`os.environ.get(...)`)
# stays at its call site so we never read env vars at import time.
# ENV_OPENROUTER_API_KEY is intentionally duplicated in agent/config.py.
# ---------------------------------------------------------------------------
ENV_OPENROUTER_API_KEY: str = "OPENROUTER_API_KEY"
ENV_RAG_TOOLKIT_DB_PATH: str = "RAG_TOOLKIT_DB_PATH"
ENV_RAG_TOOLKIT_COLLECTION: str = "RAG_TOOLKIT_COLLECTION"
ENV_XDG_DATA_HOME: str = "XDG_DATA_HOME"

# ---------------------------------------------------------------------------
# Pipeline defaults (chunking + batch)
# ---------------------------------------------------------------------------
CHUNK_SIZE: int = 4000
BATCH_SIZE: int = 100
FILE_GLOB: str = "**/*.md"

# ---------------------------------------------------------------------------
# Memory defaults
# ---------------------------------------------------------------------------
MEMORY_SQLITE_PATH_SUFFIX: str = "rag-toolkit/memory.sqlite"
MEMORY_SQLITE_TIMEOUT_S: int = 30

# ---------------------------------------------------------------------------
# UI server defaults
# ---------------------------------------------------------------------------
UI_PORT: int = 8000
UI_HOST: str = "127.0.0.1"
