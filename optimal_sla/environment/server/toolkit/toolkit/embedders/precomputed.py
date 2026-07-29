"""Pre-computed embeddings loader."""

from __future__ import annotations

from pathlib import Path


class PrecomputedEmbedder:
    """Serve pre-computed embeddings sequentially.

    Useful when embeddings are already computed (e.g. .npy files
    shipped with a HuggingFace dataset).
    """

    def __init__(self, embeddings: list[list[float]]):
        self._embeddings = embeddings
        self._index = 0

    @classmethod
    def from_numpy(cls, path: str | Path) -> PrecomputedEmbedder:
        """Load embeddings from a .npy file."""
        import numpy as np

        data = np.load(path)
        return cls(data.tolist())

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Return the next len(texts) pre-computed embeddings."""
        end = self._index + len(texts)
        if end > len(self._embeddings):
            raise IndexError(
                f"PrecomputedEmbedder exhausted: need index {end}, have {len(self._embeddings)}"
            )
        batch = self._embeddings[self._index : end]
        self._index = end
        return batch

    def reset(self) -> None:
        """Reset the index to re-serve embeddings from the start."""
        self._index = 0
