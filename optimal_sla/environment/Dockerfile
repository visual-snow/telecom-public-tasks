# Sandbox for the optimal_sla retrieval variant.
#
# The agent has no shell in this family, so this image exists to host one
# process: the stdio MCP server in server/server.py, whose single
# search_in_3gpp_requirements tool the agent calls.
#
# The corpus is baked in rather than mounted. It is 12 MB, so a volume would
# buy nothing and would make the eval depend on a populated host directory.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.9.22 /uv /usr/local/bin/uv

WORKDIR /opt/telco

COPY server/ /opt/telco/server/
COPY corpus/ /opt/telco/corpus/

# Resolve the server's dependency tree at build time so the first tool call
# does not pay for it, and fail the build on a server that cannot import.
RUN uv sync --project /opt/telco/server \
 && uv run --project /opt/telco/server python -m py_compile /opt/telco/server/server.py \
 && uv run --project /opt/telco/server python -c "import chromadb, httpx, mcp"

CMD ["sleep", "infinity"]
