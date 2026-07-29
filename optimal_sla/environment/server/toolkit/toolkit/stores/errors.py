from __future__ import annotations


class VectorStoreError(RuntimeError):
    """Base class for expected vector-store operational failures."""


class VectorStoreOpenError(VectorStoreError):
    """Raised when a configured vector-store collection cannot be opened."""
