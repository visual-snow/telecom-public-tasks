"""The operator seat: a real bash shell on the `default` NOC workstation.

Replaces the correlated flow-read wrappers. The agent drives the real monitoring
surfaces itself: the FastNetMon alert feed and ntopng's REST API.
"""

from ddos_flow_mitigation_sandbox import config
from inspect_ai.tool import Tool, tool
from inspect_ai.util import sandbox


@tool
def operator_seat() -> Tool:
    async def execute(command: str) -> str:
        """Run a shell command on the NOC operator workstation.

        Use this to read the live detector and traffic surfaces, for example:
        `tail -n 20 /alerts/fastnetmon.jsonl` for the FastNetMon attack alerts, and
        `curl -s http://172.31.20.10:3000/lua/rest/v2/get/ntopng/interfaces.lua`
        (ifid 0) plus the host/flow REST endpoints for live flow detail.

        Args:
            command: the shell command to run on the workstation.
        """
        r = await sandbox(config.DEFAULT_SERVICE).exec(["bash", "-lc", command])
        out = r.stdout
        if r.stderr:
            out += f"\n[stderr]\n{r.stderr}"
        return out or "(no output)"

    return execute
