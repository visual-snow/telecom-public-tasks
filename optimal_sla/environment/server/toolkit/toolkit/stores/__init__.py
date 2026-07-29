"""Vector store backends."""

__all__ = ["ChromaStore"]


def __getattr__(name: str):
    if name == "ChromaStore":
        from toolkit.stores.chroma import ChromaStore
        return ChromaStore
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
