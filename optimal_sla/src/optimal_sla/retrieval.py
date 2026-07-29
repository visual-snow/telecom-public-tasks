"""MCP wiring for the retrieval variant.

The telco-expert server runs over stdio inside the agent's own sandbox, so
there is no HTTP transport and no second container; Inspect starts it on
demand. The image carries the service-requirements collection and nothing
else, so the other corpora the server knows about are skipped at startup and
the agent can only reach this one.
"""

from __future__ import annotations

from inspect_ai.tool import ToolSource, mcp_server_sandbox, mcp_tools

SERVER_ROOT = "/opt/telco/server/rowter"

# Only the requirements corpus. The 3GPP wiki and the software catalog would
# let the agent search well outside what this family measures.
RETRIEVAL_TOOLS = ["search_in_3gpp_requirements"]


def retrieval_server():
    """Handle for the MCP server that Inspect launches inside the sandbox."""
    return mcp_server_sandbox(
        name="telco",
        command="uv",
        args=[
            "run",
            "--project",
            SERVER_ROOT,
            "--with",
            # mcp 2.0 dropped Server.list_tools; the server targets 1.x.
            "mcp<2",
            "python",
            f"{SERVER_ROOT}/scripts/rowter_mcp_server.py",
        ],
    )


def retrieval_tools() -> ToolSource:
    """The single retrieval tool the agent is given."""
    return mcp_tools(retrieval_server(), tools=RETRIEVAL_TOOLS)
