# Evaluation Report: optimal_sla v0.0.0 — default vs retrieval, by scaffold

Retrieval cells run 2026-08-03, inspect_ai 0.3.250, all 24 samples, 1 epoch
per cell, models via OpenRouter. The default column reuses the 2026-07-30
react matrix (see `../optimal_sla_1_0_0/evalreport/report.md`); the retrieval
cells were run to complete the three-way comparison the task's variants are
built for. Metric: `ev_score`, reported here as Score (%).

## Commands

```bash
cd optimal_sla
uv run inspect eval src/optimal_sla/task.py@optimal_sla \
  --model openrouter/<model> \
  -T use_rag=true \
  -T agent=react \            # or agent=deepagent
  --message-limit 50 \
  --max-sandboxes 8 \
  --retry-on-error 3 \
  --fail-on-error 0.25 \
  --log-dir logs/matrix-react-rag   # or logs/matrix-deepagent-rag
```

Models: `qwen/qwen3.7-flash`, `google/gemini-3-flash-preview`,
`anthropic/claude-sonnet-5`, `deepseek/deepseek-v4-flash`.

## Results

| Model | Default | react + RAG | deepagent + RAG |
| ----- | ------- | ----------- | --------------- |
| deepseek-v4-flash | 40.4 ± 3.5 | 35.8 ± 2.9 | 32.9 ± 3.1 |
| claude-sonnet-5 | 35.9 ± 3.5 | 41.4 ± 3.6 | 35.5 ± 3.0 |
| gemini-3-flash-preview | 32.6 ± 3.1 | 38.5 ± 3.5 | 34.0 ± 3.1 |
| qwen3.7-flash | 29.2 ± 3.8 | 33.0 ± 2.4 | 33.6 ± 2.5 |

Uncertainty is one standard error over the 24 samples. Figure:
`default_vs_rag.png` (three bars per model, models ordered by default score).

**Notes:**

- Retrieval under react lifts three models by 3.8 to 5.9 points and lowers
  deepseek by 4.6, so it reorders the field: deepseek leads the default
  column and sonnet leads with retrieval. Under deepagent every model lands
  in 32.9-35.5 regardless of its default, the same compression the
  2026-07-30 matrix showed without retrieval.
- At one epoch most per-model deltas sit within one to two standard errors;
  the ordering is the robust read, the magnitudes are not.
- `--retry-on-error 3 --fail-on-error 0.25` was required: samples
  intermittently lose the stdio pipe to their sandboxed retrieval server
  (`BrokenResourceError`) and succeed on retry. Without the flags a single
  broken sample aborts the whole run.
- The sonnet deepagent cell was run twice: the first attempt exhausted the
  OpenRouter key's spend limit (HTTP 402 on every request) and was rerun
  after the limit was raised.
- Logs: `optimal_sla/logs/matrix-react-rag/` and
  `optimal_sla/logs/matrix-deepagent-rag/`, one eval file per cell, all
  `success` with 24/24 samples.
