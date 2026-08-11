"""Read a matrix log directory into plain episode records.

Shared by the table and the figure so a number can never appear in one and
disagree with the other, which is what hand-transcribed results allow.
"""

import glob
import statistics
from collections import defaultdict

from inspect_ai.log import read_eval_log

from incident_recovery.scorer import PASS_CHECKS


def episodes(log_dir: str) -> list[dict]:
    rows = []
    for path in sorted(glob.glob(f"{log_dir}/*.eval")):
        log = read_eval_log(path)
        model = log.eval.model.removeprefix("openrouter/")
        for i, sample in enumerate(log.samples or [], start=1):
            score = next(iter((sample.scores or {}).values()), None)
            if score is None:
                rows.append({"model": model, "epoch": i, "errored": True})
                continue
            v, meta = score.value, (score.metadata or {})
            checks = meta.get("checks", {})
            rows.append(
                {
                    "model": model,
                    "epoch": i,
                    "errored": False,
                    "pass": bool(v.get("pass")),
                    "score": float(v.get("score", 0.0)),
                    "restored": bool(v.get("restored")),
                    "mttr_ok": bool(v.get("mttr_ok")),
                    "without_visit": bool(v.get("without_visit")),
                    "mttr_min": meta.get("mttr_min"),
                    "messages": len(sample.messages or []),
                    "capped": bool(sample.limit and sample.limit.type == "message"),
                    "earned": [c for c in PASS_CHECKS if checks.get(c)],
                    "checks": checks,
                }
            )
    return rows


def by_model(rows: list[dict]) -> dict[str, dict]:
    """Per-model score mean, SE, pass rate, and KEI rates over resolved faults."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if not r["errored"]:
            groups[r["model"]].append(r)
    out = {}
    for model, rs in groups.items():
        scores = [r["score"] for r in rs]
        resolved = [r for r in rs if r["restored"]]
        out[model] = {
            "mean": statistics.fmean(scores),
            "se": statistics.stdev(scores) / len(scores) ** 0.5 if len(scores) > 1 else 0.0,
            "pass_rate": 100 * sum(r["pass"] for r in rs) / len(rs),
            "mttr_kei": 100 * sum(r["mttr_ok"] for r in resolved) / len(resolved)
            if resolved
            else 0.0,
            "visit_kei": 100 * sum(r["without_visit"] for r in resolved) / len(resolved)
            if resolved
            else 0.0,
            "n": len(rs),
            "capped": sum(r["capped"] for r in rs),
        }
    return out
