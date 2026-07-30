# Sandbox for the optimal_sla retrieval variant.
#
# The agent has no shell in this family, so this image exists to host one
# process: the telco-expert MCP server, which Inspect starts over stdio inside
# the sandbox and whose search_in_3gpp_requirements tool the agent calls.
#
# The corpus is baked in rather than mounted. It is 12 MB, so a volume would
# buy nothing and would make the eval depend on a populated host directory.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.5.11 /uv /usr/local/bin/uv

WORKDIR /opt/telco

COPY server/ /opt/telco/server/
COPY corpus/ /opt/telco/corpus/

# Resolve the server's dependency tree at build time so the first tool call
# does not pay for it. rowter-mcp pulls rowter-toolkit and rowter-plugins by path.
RUN uv sync --project /opt/telco/server/mcp \
 && uv run --project /opt/telco/server/mcp python -c "import chromadb, mcp, rowter_mcp"

ENV ROWTER_DATA_DIR=/opt/telco/corpus

CMD ["sleep", "infinity"]
