# toolkit

The retrieval engine behind [Rowter](https://github.com/rawrter) — pluggable embedders, a
ChromaDB vector store, chunking, and an `ingest`/`search` pipeline.
[`rowter`](https://github.com/rawrter/rowter)'s search tools call into it.

## Quick start

```bash
uv sync
export OPENROUTER_API_KEY="sk-or-..."
toolkit ingest ./docs/ --db-path ./my_db     # build a vector DB from a folder of markdown
toolkit search "your question" --db-path ./my_db
```

## Python API

```python
from toolkit import ingest, search
from toolkit.embedders.openrouter import OpenRouterEmbedder
from toolkit.stores.chroma import ChromaStore

store = ChromaStore(path="./my_db", collection_name="docs")
embedder = OpenRouterEmbedder(model="openai/text-embedding-3-small")

ingest("./docs/", store=store, embedder=embedder)
results = search("your question", store=store, embedder=embedder, n_results=5)
```

Embedders and stores are Protocols — swap in your own. Part of [Rowter](https://github.com/rawrter); an editable dependency of `rowter`.

## Tests

```bash
uv run pytest          # network tests excluded by default; add -m network to include them
```
