"""Regenerate assets/scaffold_comparison.png from the scaffold results table.

Run with `uv run --with matplotlib --with numpy scripts/make_scaffold_figure.py`;
matplotlib is not a task dependency and stays out of the eval environment.
Numbers come from findings/matrix-v1.0.0.md.
"""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

MODELS = [
    "Claude\nSonnet 5",
    "DeepSeek\nV4 Flash",
    "Qwen3.7\nFlash",
    "Gemini 3\nFlash Preview",
]
# IG1339 automation rate (%) and episode-clustered stderr, same order as MODELS.
REACT = [(100.0, 0.0), (53.3, 6.7), (40.0, 0.0), (26.7, 13.3)]
DEEPAGENT = [(80.0, 11.5), (40.0, 0.0), (20.0, 11.5), (0.0, 0.0)]

BG = "#f0ede4"
ORANGE = "#e8703a"
GRAY = "#6b6560"

fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=150)
fig.patch.set_facecolor(BG)
ax.set_facecolor(BG)

x = np.arange(len(MODELS))
width = 0.35
for offset, data, color, label in (
    (-width / 2, REACT, ORANGE, "react"),
    (width / 2, DEEPAGENT, GRAY, "deepagent"),
):
    ax.bar(
        [xi + offset for xi in x],
        [d[0] for d in data],
        width,
        yerr=[d[1] for d in data],
        capsize=5,
        color=color,
        label=label,
        error_kw={"elinewidth": 1.5},
    )

ax.set_title("Automation rate by scaffold", fontsize=20, fontweight="bold", pad=15)
ax.set_ylabel("IG1339 automation rate (%)", fontsize=13)
ax.set_xticks(x)
ax.set_xticklabels(MODELS, fontsize=12)
ax.legend(title="1 sample, 3 epochs, identical budgets", fontsize=12, title_fontsize=12)
ax.spines[["top", "right"]].set_visible(False)

out = Path(__file__).parent.parent / "assets" / "scaffold_comparison.png"
out.parent.mkdir(exist_ok=True)
fig.tight_layout()
fig.savefig(out, facecolor=BG)
print(f"wrote {out}")
