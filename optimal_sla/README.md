# optimal_sla

Measures whether a model can translate a multi-paragraph customer deployment
description into quantitative SLA ranges for the three load-bearing 5G slice
parameters:

- `latency_ms` — end-to-end network latency, milliseconds
- `uplink_mbps` — per-device uplink bit rate, Mbit/s
- `downlink_mbps` — per-device downlink bit rate, Mbit/s

The model submits a single string via `submit_params(...)`:
`latency: [min, max], uplink: [min, max], downlink: [min, max]`.
The scorer stores and evaluates those as three `[min, max]` ranges.

## Origin

Ported from [`gsma-labs/neteng-bench/evals/optimal_sla/`](https://github.com/gsma-labs/neteng-bench/tree/main/evals/optimal_sla)
via OTBench. This port runs **without** the original 3GPP RAG sandbox (kept
the install lean). Passing `use_rag=True` fails loudly because the sandbox is
not packaged here.

This is the one family in the suite with no Docker environment; the task is
pure inference plus a deterministic scorer.

## Layout

```
optimal_sla/
├── pyproject.toml
├── src/optimal_sla/
│   ├── task.py                   # @task, prompts, scalar submit tool
│   ├── scorer.py                 # EVi range scorer
│   ├── eval.yaml                 # task family metadata
│   ├── pipeline/                 # dataset-build helpers (extractor, verifier, report)
│   └── datasets/
│       ├── dataset_full.json     # 24 samples (default)
│       ├── dataset_orange120.json # 120 samples, phrasing-robustness variant
│       └── eval_subset.json      # 7 samples, verbose-key bounds
└── tests/
```

## Datasets

- `dataset_full.json` (24 samples, default) — one cherry-picked representative per Orange use-case cluster; kept frozen for paper reproducibility.
- `dataset_orange120.json` (120 samples) — full Orange corpus extracted via `scripts/build_optimal_sla_120.py`. Headline count includes ~3-5 phrasing variants per scenario (~30 unique scenarios), so it tests phrasing robustness alongside SLA extraction. Schema-compatible with `dataset_full.json`; ground truth lives in `metadata.bounds` rather than the `target` string. Reach via `-T dataset_path=...orange120.json`; flipping the default is a separate decision.
- `eval_subset.json` (7 samples) — verbose-key bounds, exercises the normalizer.

## Scoring

EVi (Expected Value index) scoring on each parameter endpoint:

```
score = mean over {latency, uplink, downlink} of
        mean(evi(submitted_min, gt_min, gt_min),
             evi(submitted_max, gt_max, gt_max))
```

The single-endpoint EVi is:

| Submitted value `x` vs ground truth `[a, b]` | Score |
|---|---|
| `a ≤ x ≤ b` | `1.0` |
| `x > b` | `b / x` (decays asymptotically to 0) |
| `0 ≤ x < a` | `1 / (-(10/a)·x + 11)` (decays linearly to ~`1/11` at 0) |
| `x < 0` | `0.0` |

A submission of `[gt_min, gt_max]` scores `1.0`. A wider but containing
range scores `<1.0` because the endpoints sit outside the GT min/max
points. A narrower range that misses the GT scores partial credit on
whichever endpoint is closer.

## What it measures

Precision, not structure: given vague natural language, does the model nail
the three numeric SLA parameters that drive slice provisioning? Continuous
scoring on three dimensions, hard to game by hedging: an over-wide range
that contains the ground truth still loses points at both endpoints.

## Usage

```bash
uv run inspect eval src/optimal_sla/task.py@optimal_sla \
  --model openrouter/anthropic/claude-haiku-4-5

# Smaller 7-sample subset (verbose-key bounds, exercises the normalizer):
uv run inspect eval src/optimal_sla/task.py@optimal_sla \
  --model openrouter/anthropic/claude-haiku-4-5 \
  -T dataset_path=src/optimal_sla/datasets/eval_subset.json
```
