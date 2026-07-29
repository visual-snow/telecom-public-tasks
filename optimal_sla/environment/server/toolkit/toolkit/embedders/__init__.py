"""Embedding backends."""

__all__ = ["OpenRouterEmbedder", "PrecomputedEmbedder"]


def __getattr__(name: str):
    if name == "OpenRouterEmbedder":
        from toolkit.embedders.openrouter import OpenRouterEmbedder
        return OpenRouterEmbedder
    if name == "PrecomputedEmbedder":
        from toolkit.embedders.precomputed import PrecomputedEmbedder
        return PrecomputedEmbedder
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
