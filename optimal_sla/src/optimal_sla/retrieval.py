"""MCP wiring for the retrieval variant.

The rowter-mcp server (the retrieval toolkit's stdio MCP entry point) runs
inside the agent's own sandbox, so there is no HTTP transport and no second
container; Inspect starts it on demand. The image carries the
service-requirements collection and nothing else, so the other corpora the
server knows about are skipped at startup, and the ``mcp_tools`` filter below
keeps the always-available catalog tools out of the agent's reach.
"""

from __future__ import annotations

from inspect_ai.tool import ToolSource, mcp_server_sandbox, mcp_tools

SERVER_ROOT = "/opt/telco/server/mcp"

# Only the requirements corpus. The 3GPP wiki and the software catalog would
# let the agent search well outside what this family measures.
RETRIEVAL_TOOLS = ["search_in_3gpp_requirements"]


def retrieval_server():
    """Handle for the MCP server that Inspect launches inside the sandbox."""
    return mcp_server_sandbox(
        name="telco",
        command="uv",
        args=["run", "--project", SERVER_ROOT, "rowter-mcp"],
    )


def retrieval_tools() -> ToolSource:
    """The single retrieval tool the agent is given."""
    return mcp_tools(retrieval_server(), tools=RETRIEVAL_TOOLS)
