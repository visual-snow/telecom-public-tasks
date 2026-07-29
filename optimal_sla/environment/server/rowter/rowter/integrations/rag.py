"""Public adapter for the RAG retrieval tool integration.

Re-exports VectorSearchTool and VectorSearchResult so consumers (UI server,
evals) can wire retrieval without reaching into `rowter._agent`.
"""

from rowter._agent.integrations.rag import (  # noqa: F401
    VectorSearchResult,
    VectorSearchTool,
)

__all__ = ["VectorSearchResult", "VectorSearchTool"]
