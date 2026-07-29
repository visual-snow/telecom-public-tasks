# plugins

Curated data-source + tool plugins for [Rowter](https://github.com/rawrter). Each plugin is
a folder under `plugins/` with a `manifest.yaml` and an `icon.svg`, validated in CI against
`schema/plugin.schema.json`.

A manifest declares a **data source** and the **tools** that expose it — each tool binds a
`name` to an `impl` (a tool factory in [`rowter`](https://github.com/rawrter/rowter)) plus
config. [`studio`](https://github.com/rawrter/studio) loads enabled plugins on demand.

## A minimal plugin

```yaml
# plugins/my-corpus/manifest.yaml
schema_version: 1
name: my-corpus
display_name: My Corpus
description: Search my documents.
icon: icon.svg
source:
  type: huggingface
  repo: org/my_vector_db
  subpath: my_corpus
tools:
  - name: search_my_corpus
    impl: vector-search          # a tool factory provided by rowter
    label: Search My Corpus
    description: Find passages in my corpus.
    config:
      collection: my-corpus-rt
      db_subpath: vector_dbs/my_corpus
```

Drop the folder in, and the tool appears in studio. Part of [Rowter](https://github.com/rawrter).
