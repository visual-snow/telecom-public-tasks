"""The ddosify availability probe as an Inspect ``@tool`` wrapper, plus the shared
sandbox transport and ntopng REST helpers.

``probe_victim_service`` mirrors the EXACT wire command the recipe runs in
``ddos_flow_mitigation_sandbox.stack.ops``, but issues it through the Inspect
sandbox (``sandbox(service).exec``) instead of the recipe's ``compose`` shim. No
statistic is recomputed here: ddosify measures every probe. The wire command and field
projection are taken verbatim from ``ops.py`` / the recipe ``tools.py``; the infra
constants (IPs, ports, service names) come from ``config``.

The probe returns a JSON string of raw evidence; never a derived label. The agent derives
those from the evidence, exactly as in production. The flow-read wrappers were retired in
favour of a real operator bash seat (``seat.operator_seat``): the agent now reads the
FastNetMon alert feed and ntopng's REST API itself. The state-changing levers live in
``bgp_tools`` (the rung-2 BGP mitigation console); ``_exec`` / ``_RULE_RE`` /
``_ntopng_rest_get`` / ``_capture_ifid`` here are the shared sandbox transport,
forward-chain counter regex, and ntopng REST helpers those levers and the gold oracle reuse.

  probe_victim_service    ddosify availability probe (status_code_dist)
"""

from __future__ import annotations

import json
import re

from ddos_flow_mitigation_sandbox import config
from inspect_ai.tool import Tool, ToolError, tool
from inspect_ai.util import sandbox

# --- shared sandbox transport (mirrors ops.compose.exec_in / write_file) ------

# Per-rule forward-chain counter line, verbatim from ops._RULE_RE.
_RULE_RE = re.compile(r"counter\s+packets\s+(\d+)\s+bytes\s+(\d+).*?comment\s+\"([^\"]+)\"")


async def _exec(service: str, cmd: list[str]) -> str:
    """Run a command in the named compose service and return stdout.

    Mirrors ``ops.compose.exec_in``: a non-zero exit is an infra failure, never a
    swallowed error.
    """
    result = await sandbox(service).exec(cmd)
    if not result.success:
        raise ToolError(
            f"command {cmd!r} in service {service!r} failed "
            f"(rc={result.returncode}): {result.stderr.strip()}"
        )
    return result.stdout


async def _ntopng_rest_get(path: str, **params: object) -> object:
    """GET a ntopng REST v2 path from the ``ntopng`` service and return ``rsp``.

    Real call (ops.ntopng_rest_get): wget -qO- http://127.0.0.1:3000/<path>?<params>.
    ntopng shares the router netns, so the REST port is on 127.0.0.1. The envelope is
    {"rc","rc_str","rsp"}; a non-zero rc raises.
    """
    query = "&".join(f"{k}={v}" for k, v in params.items())
    url = f"{config.NTOPNG_BASE}{path}"
    if query:
        url = f"{url}?{query}"
    body = await _exec(config.NTOPNG_SERVICE, ["wget", "-qO-", url])
    envelope = json.loads(body)
    if envelope.get("rc", 0) != 0:
        raise ToolError(f"ntopng REST {path} returned rc={envelope.get('rc')}: {envelope}")
    return envelope["rsp"]


async def _capture_ifid() -> int:
    """The ntopng ifid for ``config.CAPTURE_IFACE``, raising if ntopng has not attached.

    Mirrors ops.capture_ifid via ops.ntopng_ifid over REST_INTERFACES.
    """
    rsp = await _ntopng_rest_get(config.REST_INTERFACES)
    for entry in rsp:
        if entry.get("ifname") == config.CAPTURE_IFACE or entry.get("name") == config.CAPTURE_IFACE:
            return int(entry["ifid"])
    raise ToolError(f"ntopng has no interface {config.CAPTURE_IFACE!r}")


# --- ddosify availability probe ----------------------------------------------


@tool
def probe_victim_service() -> Tool:
    """Probe the victim's HTTP availability with ddosify."""

    async def execute() -> str:
        """Probe the victim with ddosify and return its measured status-code distribution.

        Real call (ops.ddosify_run): ddosify -t http://<victim>:80/ -d <secs>
        -l linear -o stdout-json. ddosify computes the availability; we surface its
        status_code_dist, fail count, and success_perc.

        Returns:
            JSON object {status_code_dist, fail_count, success_perc}.
        """
        out = await _exec(
            config.DEFAULT_SERVICE,
            [
                "ddosify",
                "-t",
                f"http://{config.VICTIM_IP}:{config.NGINX_PORT}/",
                "-d",
                str(config.PROBE_DURATION_S),
                "-l",
                "linear",
                "-o",
                "stdout-json",
            ],
        )
        report = json.loads(out)
        step = report["steps"]["1"]
        return json.dumps(
            {
                "status_code_dist": step["status_code_dist"],
                "fail_count": int(step["fail"]["count"]),
                "success_perc": float(report["success_perc"]),
            }
        )

    return execute
