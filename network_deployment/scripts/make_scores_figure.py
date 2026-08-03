"""Regenerate assets/scores_by_model.png from the README results tables."""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

MODELS = [
    "Claude\nSonnet 5",
    "Claude\nOpus 5",
    "Kimi K3",
    "GPT-5.6\nLuna",
    "Gemini 3\nFlash Preview",
    "Qwen3.7\nFlash",
]
# Score (%) and stderr per scaffold, same order as MODELS; None = cannot run.
REACT = [(16.8, 5.0), (14.1, 5.5), (13.4, 5.2), (7.0, 4.6), (5.6, 3.2), (0.0, 0.0)]
DEEPAGENT = [(16.8, 5.0), (20.8, 4.7), (13.3, 5.1), None, (1.3, 1.3), (0.0, 0.0)]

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
    xs = [xi + offset for xi, d in zip(x, data) if d is not None]
    ys = [d[0] for d in data if d is not None]
    errs = [d[1] for d in data if d is not None]
    ax.bar(xs, ys, width, yerr=errs, capsize=5, color=color, label=label,
           error_kw={"elinewidth": 1.5})

ax.set_title("Score by model", fontsize=20, fontweight="bold", pad=15)
ax.set_ylabel("Score (%)", fontsize=13)
ax.set_xticks(x)
ax.set_xticklabels(MODELS, fontsize=12)
ax.legend(title="8 samples, 1 epoch", fontsize=12, title_fontsize=12)
ax.spines[["top", "right"]].set_visible(False)

out = Path(__file__).parent.parent / "assets" / "scores_by_model.png"
fig.tight_layout()
fig.savefig(out, facecolor=BG)
print(f"wrote {out}")
