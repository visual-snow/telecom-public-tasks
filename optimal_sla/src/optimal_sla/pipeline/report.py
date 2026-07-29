"""Markdown build-report writer for the Orange-120 extraction pipeline."""

from __future__ import annotations


def _fmt_range(r: dict | None) -> str:
    if r is None:
        return "-"
    return f"[{r['min']:g}, {r['max']:g}]"


def format_report(rows: list[dict], *, total: int) -> str:
    accepted = [r for r in rows if r["verdict"] == "ACCEPT"]
    dropped = [r for r in rows if r["verdict"] == "DROP"]
    verify_fail = [r for r in accepted if not r["verifier"]["ok"]]
    suspicious = [r for r in dropped if r["suspicious_keys"]]

    lines: list[str] = []
    lines.append("# optimal_sla Orange-120 build report")
    lines.append("")
    lines.append(
        f"**Counts:** accepted: {len(accepted)}/{total}, "
        f"dropped: {len(dropped)}/{total}, "
        f"verify_fail: {len(verify_fail)}, "
        f"suspicious_drop: {len(suspicious)}"
    )
    lines.append("")

    lines.append("## Per-sample table")
    lines.append("")
    lines.append("| orange_id | verdict | latency_ms | uplink_mbps | downlink_mbps | notes / reason |")
    lines.append("|---|---|---|---|---|---|")
    for r in rows:
        if r["verdict"] == "ACCEPT":
            lines.append(
                f"| {r['orange_id']} | ACCEPT | {_fmt_range(r['latency_ms'])} | "
                f"{_fmt_range(r['uplink_mbps'])} | {_fmt_range(r['downlink_mbps'])} | "
                f"{r.get('notes', '') or ''} |"
            )
        else:
            lines.append(
                f"| {r['orange_id']} | DROP | - | - | - | {r.get('reason', '')} |"
            )
    lines.append("")

    if verify_fail:
        lines.append("## VERIFY_FAIL — accepted but does not reconcile with raw")
        lines.append("")
        for r in verify_fail:
            lines.append(f"### orange_id {r['orange_id']}")
            lines.append("")
            for err in r["verifier"]["errors"]:
                lines.append(f"- {err}")
            lines.append("")

    if suspicious:
        lines.append("## SUSPICIOUS_DROP — dropped but had SLA-shaped keys")
        lines.append("")
        for r in suspicious:
            lines.append(f"### orange_id {r['orange_id']}")
            lines.append("")
            lines.append(f"Drop reason: {r.get('reason', '')}")
            lines.append("")
            lines.append("Unmatched keys:")
            for k in r["suspicious_keys"]:
                lines.append(f"- `{k}`")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"
