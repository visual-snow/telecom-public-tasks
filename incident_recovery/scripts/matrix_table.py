"""Render the findings tables straight from a matrix log directory.

The 3-series tables were transcribed by hand, which is how a results document
drifts away from the logs it claims to summarise. These are derived, so they
cannot.

    uv run python scripts/matrix_table.py logs/matrix-react
"""

import glob
import statistics
import sys
from collections import defaultdict

from inspect_ai.log import read_eval_log

from incident_recovery.scorer import DIAGNOSTIC_CHECKS, PASS_CHECKS

LOG_DIR = sys.argv[1] if len(sys.argv) > 1 else "logs/matrix-react"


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
            earned = [c for c in PASS_CHECKS if checks.get(c)]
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
                    "earned": earned,
                    "diagnostics": [c for c in DIAGNOSTIC_CHECKS if checks.get(c)],
                }
            )
    return rows


def earned_label(row: dict) -> str:
    if len(row["earned"]) == len(PASS_CHECKS):
        return "all five"
    if not row["earned"]:
        return "none"
    missing = [c for c in PASS_CHECKS if c not in row["earned"]]
    if len(missing) == 1:
        return f"all but {missing[0]}"
    return ", ".join(row["earned"])


def main() -> None:
    rows = episodes(LOG_DIR)
    ok = [r for r in rows if not r["errored"]]
    if not ok:
        print(f"no scored samples in {LOG_DIR}")
        return

    print("### Per episode\n")
    print("| Model | Ep | Pass | Score | MTTR min | MTTR KEI | No-visit KEI | Checks earned |")
    print("|---|---|---|---|---|---|---|---|")
    for r in ok:
        mttr = f"{r['mttr_min']:.2f}" if r["mttr_min"] is not None else "n/a"
        print(
            f"| `{r['model']}` | {r['epoch']} | {'yes' if r['pass'] else 'no'} "
            f"| {r['score']:.0f} | {mttr} | {int(r['mttr_ok'])} "
            f"| {int(r['without_visit'])} | {earned_label(r)} |"
        )

    by_model: dict[str, list[dict]] = defaultdict(list)
    for r in ok:
        by_model[r["model"]].append(r)

    print("\n### Per model\n")
    print("| Model | Score mean | SE | Pass rate | MTTR KEI | No-visit KEI | n |")
    print("|---|---|---|---|---|---|---|")
    stats = {}
    for model, rs in sorted(
        by_model.items(), key=lambda kv: -statistics.fmean(x["score"] for x in kv[1])
    ):
        scores = [r["score"] for r in rs]
        mean = statistics.fmean(scores)
        se = statistics.stdev(scores) / len(scores) ** 0.5 if len(scores) > 1 else 0.0
        resolved = [r for r in rs if r["restored"]]
        # KEI denominator is resolved faults, not episodes: an unresolved fault
        # leaves the denominator rather than counting as a miss.
        mttr_kei = 100 * sum(r["mttr_ok"] for r in resolved) / len(resolved) if resolved else 0.0
        visit_kei = (
            100 * sum(r["without_visit"] for r in resolved) / len(resolved) if resolved else 0.0
        )
        passes = 100 * sum(r["pass"] for r in rs) / len(rs)
        stats[model] = (mean, se)
        print(
            f"| `{model}` | {mean:.1f} | {se:.1f} | {passes:.0f}% "
            f"| {mttr_kei:.0f}% | {visit_kei:.0f}% | {len(rs)} |"
        )

    print("\nEpisode-clustered SEs, pairwise 95% CIs:\n")
    print("| Pair | Diff | 95% CI | Verdict |")
    print("|---|---|---|---|")
    names = list(stats)
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            diff = stats[a][0] - stats[b][0]
            ci = 1.96 * (stats[a][1] ** 2 + stats[b][1] ** 2) ** 0.5
            sep = "separable" if abs(diff) > ci else "not separable"
            sa, sb = a.split("/")[-1], b.split("/")[-1]
            print(f"| {sa} - {sb} | {diff:+.1f} | ±{ci:.1f} | {sep} |")

    resolved = [r for r in ok if r["restored"]]
    print(
        f"\nFleet: score {statistics.fmean(r['score'] for r in ok):.1f}, "
        f"{len(resolved)}/{len(ok)} episodes resolved the fault, "
        f"MTTR KEI {100 * sum(r['mttr_ok'] for r in resolved) / len(resolved):.0f}%, "
        f"without-visit KEI "
        f"{100 * sum(r['without_visit'] for r in resolved) / len(resolved):.0f}% "
        "over resolved faults."
    )
    errored = [r for r in rows if r["errored"]]
    if errored:
        print(f"\nERRORED, excluded from every table above: {len(errored)} sample(s)")


main()
