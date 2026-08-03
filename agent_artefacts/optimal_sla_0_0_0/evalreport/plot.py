"""Three bars per model (default, react+RAG, deepagent+RAG) in the house style
of agent_artefacts/optimal_sla_1_0_0/evalreport/react_vs_deepagent.png:
cream canvas, rounded lighter card, terracotta react / pale peach deepagent."""

import sys
from pathlib import Path

from inspect_ai.log import list_eval_logs, read_eval_log

LOGS = Path(__file__).resolve().parents[3] / "optimal_sla" / "logs"
BG = "#EBE7DE"
CARD = "#F5F2EB"
INK = "#1F1F1F"
CONDITIONS = [
    ("default", "matrix-react", "#B9B1A4"),
    ("react() + RAG", "matrix-react-rag", "#DD7050"),
    ("deepagent() + RAG", "matrix-deepagent-rag", "#F0D0BD"),
]
MODEL_LABELS = {
    "qwen/qwen3.7-flash": "Qwen 3.7 Flash",
    "google/gemini-3-flash-preview": "Gemini 3 Flash",
    "anthropic/claude-sonnet-5": "Claude Sonnet 5",
    "deepseek/deepseek-v4-flash": "DeepSeek V4 Flash",
}


def collect(log_dir: Path) -> dict:
    out = {}
    for info in list_eval_logs(str(log_dir)):
        log = read_eval_log(info, header_only=True)
        if log.status != "success" or not log.results:
            print(f"  skipping {info.name}: status={log.status}", file=sys.stderr)
            continue
        model = log.eval.model.removeprefix("openrouter/")
        metrics = log.results.scores[0].metrics
        out[model] = (metrics["mean"].value * 100, metrics["stderr"].value * 100)
    return out


data = {label: collect(LOGS / d) for label, d, _ in CONDITIONS}
for label, cells in data.items():
    print(f"{label}: {len(cells)} cells")
    for m, (mean, se) in sorted(cells.items(), key=lambda kv: -kv[1][0]):
        print(f"  {m:35s} {mean:5.1f} ± {se:.1f}")

if "--plot" not in sys.argv:
    sys.exit(0)

import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

plt.rcParams["font.family"] = "sans-serif"
plt.rcParams["font.sans-serif"] = ["Avenir Next", "Avenir", "Helvetica Neue", "Arial"]

models = sorted(data["default"], key=lambda m: -data["default"][m][0])
x = range(len(models))
width = 0.26

fig, ax = plt.subplots(figsize=(16, 9), dpi=120)
fig.patch.set_facecolor(BG)
# ponytail: rounded card drawn in figure coords behind the axes, eyeballed to the old figure
card = FancyBboxPatch(
    (0.03, 0.05), 0.94, 0.79, transform=fig.transFigure, zorder=0,
    boxstyle="round,pad=0.005,rounding_size=0.02", facecolor=CARD, edgecolor="none",
)
fig.add_artist(card)
ax.set_facecolor(CARD)
ax.set_position((0.11, 0.14, 0.82, 0.6))

for i, (label, _, color) in enumerate(CONDITIONS):
    means = [data[label].get(m, (float("nan"), 0))[0] for m in models]
    errs = [data[label].get(m, (float("nan"), 0))[1] for m in models]
    ax.bar(
        [xi + (i - 1) * (width + 0.02) for xi in x], means, width,
        yerr=errs, capsize=6, label=label, color=color, zorder=2,
        error_kw={"linewidth": 2.2, "capthick": 2.2, "ecolor": "black"},
    )

ax.set_xticks(list(x))
ax.set_xticklabels([MODEL_LABELS.get(m, m) for m in models], fontsize=20, color=INK)
ax.set_ylabel("Score (%, higher=better)", fontsize=19, color=INK)
ax.set_ylim(0, 68)
ax.set_yticks(range(0, 60, 10))
ax.tick_params(axis="y", labelsize=18, colors=INK, length=6, width=1.5)
ax.tick_params(axis="x", length=0, pad=14)
for side in ("top", "right"):
    ax.spines[side].set_visible(False)
for side in ("left", "bottom"):
    ax.spines[side].set_color(INK)
    ax.spines[side].set_linewidth(1.8)
leg = ax.legend(fontsize=19, frameon=True, loc="upper right", borderpad=1.0,
                labelspacing=0.9, handlelength=1.4, handleheight=1.2)
leg.get_frame().set_facecolor(CARD)
leg.get_frame().set_edgecolor("#B9B1A4")
fig.suptitle("SLA parameters eval", fontsize=34, fontweight="bold", color=INK, y=0.94)
out = sys.argv[sys.argv.index("--plot") + 1]
fig.savefig(out, facecolor=BG)
print(f"wrote {out}")
