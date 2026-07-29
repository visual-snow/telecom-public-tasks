"""Host-side reader for the FastNetMon alert feed (one JSON line per ban/unban)."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from ddos_flow_mitigation_sandbox import config
from inspect_ai.util import sandbox


def parse_alert_lines(text: str) -> list[dict]:
    """Parse the JSONL feed text into a list of alert dicts; skip blank/malformed lines."""
    alerts: list[dict] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            alerts.append(json.loads(line))
        except json.JSONDecodeError:
            continue  # partially-written tail line; skip silently
    return alerts


def _ts_epoch(ts: str) -> float:
    """'2026-07-11T17:45:03Z' -> epoch seconds (UTC)."""
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()


def first_ban_ts(alerts: list[dict], since: float | None = None) -> float | None:
    """Earliest epoch ts among ban alerts with (since is None or ts >= since); else None."""
    bans = [_ts_epoch(a["ts"]) for a in alerts if a.get("action") == "ban"]
    bans = [t for t in bans if since is None or t >= since]
    return min(bans) if bans else None


async def read_alerts(service: str = config.FASTNETMON_SERVICE) -> list[dict]:
    """cat the alert file from the fastnetmon service and parse it; [] if the file is absent."""
    r = await sandbox(service).exec(["cat", config.ALERT_FILE])
    if not r.success:
        return []
    return parse_alert_lines(r.stdout)
