"""Regenerate assets/scores_by_model.png from the roster results table.

Run with `uv run --with matplotlib --with numpy scripts/make_scores_figure.py`;
matplotlib is not a task dependency and stays out of the eval environment.
Numbers are read from the eval logs, not restated here, so the figure and
findings/matrix-v1.0.0.md cannot disagree.
"""

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from matrix_data import by_model, episodes  # noqa: E402

LOG_DIR = sys.argv[1] if len(sys.argv) > 1 else "logs/matrix-react"
_stats = by_model(episodes(LOG_DIR))
_order = sorted(_stats, key=lambda m: -_stats[m]["mean"])

_LABELS = {
    "anthropic/claude-sonnet-5": "Claude\nSonnet 5",
    "openai/gpt-5.6-sol": "GPT-5.6\nSol",
    "openai/gpt-5.6-luna-pro": "GPT-5.6\nLuna Pro",
    "deepseek/deepseek-v4-flash": "DeepSeek\nV4 Flash",
    "qwen/qwen3.7-flash": "Qwen3.7\nFlash",
    "google/gemini-3-flash-preview": "Gemini 3\nFlash Preview",
}
MODELS = [_LABELS.get(m, m.replace("/", "\n")) for m in _order]
# IG1339 automation rate (%) and episode-clustered stderr.
AUTOMATION = [(_stats[m]["mean"], _stats[m]["se"]) for m in _order]
# Binary pass rate (%): all five pass checks held.
PASS = [(_stats[m]["pass_rate"], 0.0) for m in _order]

BG = "#f0ede4"
ORANGE = "#e8703a"
GRAY = "#6b6560"

fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150)
fig.patch.set_facecolor(BG)
ax.set_facecolor(BG)

x = np.arange(len(MODELS))
width = 0.35
for offset, data, color, label in (
    (-width / 2, AUTOMATION, ORANGE, "automation rate"),
    (width / 2, PASS, GRAY, "pass rate"),
):
    xs = [xi + offset for xi, d in zip(x, data, strict=True) if d is not None]
    ys = [d[0] for d in data if d is not None]
    errs = [d[1] for d in data if d is not None]
    ax.bar(
        xs,
        ys,
        width,
        yerr=errs,
        capsize=5,
        color=color,
        label=label,
        error_kw={"elinewidth": 1.5},
    )

ax.set_title("Score by model", fontsize=20, fontweight="bold", pad=15)
ax.set_ylabel("Score (%)", fontsize=13)
ax.set_xticks(x)
ax.set_xticklabels(MODELS, fontsize=12)
ax.legend(title="1 sample, 3 epochs", fontsize=12, title_fontsize=12)
ax.spines[["top", "right"]].set_visible(False)

out = Path(__file__).parent.parent / "assets" / "scores_by_model.png"
out.parent.mkdir(exist_ok=True)
fig.tight_layout()
fig.savefig(out, facecolor=BG)
print(f"wrote {out}")
