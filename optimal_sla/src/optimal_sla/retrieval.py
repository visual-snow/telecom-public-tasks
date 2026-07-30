"""MCP wiring for the retrieval variant.

The retrieval server runs inside the agent's own sandbox, so there is no
HTTP transport and no second container; Inspect starts it over stdio on
demand. The server exposes exactly one tool, search_in_3gpp_requirements
over the corpus baked into the image, so there is nothing to filter.
"""

from __future__ import annotations

from inspect_ai.tool import ToolSource, mcp_server_sandbox, mcp_tools

SERVER_ROOT = "/opt/telco/server"


def retrieval_server():
    """Handle for the MCP server that Inspect launches inside the sandbox."""
    return mcp_server_sandbox(
        name="telco",
        command="uv",
        args=["run", "--project", SERVER_ROOT, "python", f"{SERVER_ROOT}/server.py"],
    )


def retrieval_tools() -> ToolSource:
    """The single retrieval tool the agent is given."""
    return mcp_tools(retrieval_server())
