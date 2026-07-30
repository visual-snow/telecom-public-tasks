# rowter-mcp

<!-- mcp-name: io.github.rawrter/rowter-mcp -->

Stdio MCP server exposing read-only telecom-standards retrieval:
vector search over 3GPP / GSMA / ORAN / CAMARA / telco-wiki corpora
and a telecom software catalog (works out of the box, no download needed).

## Install & run

    uvx rowter-mcp                 # serve over stdio (catalog-only until data is downloaded)
    uvx rowter-mcp download        # fetch the vector databases from Hugging Face (GBs)

Vector search additionally needs `OPENROUTER_API_KEY` in the environment
(query embeddings).

## Client configuration

Claude Code / Cursor / Gemini CLI (`mcpServers` JSON):

    { "mcpServers": { "telco": { "command": "uvx", "args": ["rowter-mcp"] } } }

Codex (`~/.codex/config.toml`):

    [mcp_servers.telco]
    command = "uvx"
    args = ["rowter-mcp"]
    startup_timeout_sec = 20
    env_vars = ["OPENROUTER_API_KEY"]

Part of [Rowter](https://github.com/rawrter/studio).
