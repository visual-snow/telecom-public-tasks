# rowter

The Rowter agent — the runtime behind [`studio`](https://github.com/rawrter/studio).

`rowter` is everything that decides what Rowter does: the tool-calling loop (harness), the
prompts and profiles that set its behaviour, the tool schema, every native tool (`ask_user`,
`save_memory`, vector search, knowledge bases), and the host that loads
[`plugins`](https://github.com/rawrter/plugins). It calls
[`toolkit`](https://github.com/rawrter/toolkit) for retrieval.

Run or evaluate Rowter from here without the app, or change how it behaves.

## What's inside

- **Harness** — the streaming tool-calling loop (`rowter/_agent/harness.py`).
- **Tool schema & registry** — the `Tool` protocol (`rowter/_agent/tools.py`) and `TOOL_IMPLS` (`rowter/_agent/integrations/_registry.py`).
- **Native tools** — `ask_user`, `save_memory`, vector search, catalog, knowledge bases (`rowter/_agent/integrations/`).
- **Prompts & profiles** — `rowter/profiles.py` and the prompt set (`rowter/prompts/`).
- **Knowledge engine** — the living-wiki build/search (`rowter/knowledge/`).

## How tools work

A tool conforms to the `Tool` protocol and is registered by name in `TOOL_IMPLS`.
A [`plugins`](https://github.com/rawrter/plugins) manifest binds a tool name to one of
those `impl`s plus config — that's how a data source becomes a callable tool in studio. See
[a minimal plugin](https://github.com/rawrter/plugins#a-minimal-plugin) for a worked example.

## Develop

```bash
uv sync
uv run pytest -v      # or: make test
```

Part of [Rowter](https://github.com/rawrter). Editable deps: `rowter → toolkit → plugins`.
