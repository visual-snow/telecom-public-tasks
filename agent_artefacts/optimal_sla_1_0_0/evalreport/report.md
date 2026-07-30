# Evaluation Report: optimal_sla v1.0.0

Run 2026-07-30, inspect_ai 0.3.250, `dataset_full` (24 samples), 1 epoch,
closed-book (no retrieval, no sandbox), models via OpenRouter. Metric:
`ev_score` (endpoint EVi averaged over parameters). `--message-limit 50`
overrides the task default of 8.

## Commands

```bash
cd optimal_sla
uv run inspect eval src/optimal_sla/task.py@optimal_sla \
  --model openrouter/<model> \
  -T agent=react        # or agent=deepagent
  --message-limit 50 \
  --log-dir logs/matrix-react   # or logs/matrix-deepagent
```

Models: `qwen/qwen3.7-flash`, `google/gemini-3-flash-preview`,
`anthropic/claude-sonnet-5`, `deepseek/deepseek-v4-flash`.

## Results — react (task default agent)

| Model | Provider | ev_score | Stderr | Wall | Agent s/sample | Invalid |
| ----- | -------- | -------- | ------ | ---- | -------------- | ------- |
| deepseek-v4-flash | DeepSeek | 0.404 | 0.035 | 1.4m | 50.8 | 0/24 |
| claude-sonnet-5 | Anthropic | 0.359 | 0.035 | 0.6m | 23.1 | 0/24 |
| gemini-3-flash-preview | Google | 0.326 | 0.031 | 0.5m | 8.6 | 0/24 |
| qwen3.7-flash | Qwen | 0.292 | 0.038 | 12.8m | 138.6 | 0/24 |

## Results — deepagent

| Model | Provider | ev_score | Stderr | Wall | Agent s/sample | Invalid |
| ----- | -------- | -------- | ------ | ---- | -------------- | ------- |
| deepseek-v4-flash | DeepSeek | 0.412 | 0.032 | 2.8m | 90.4 | 0/24 |
| qwen3.7-flash | Qwen | 0.398 | 0.035 | 0.6m | 20.8 | 0/24 |
| gemini-3-flash-preview | Google | 0.370 | 0.038 | 1.3m | 37.5 | 0/24 |
| claude-sonnet-5 | Anthropic | 0.337 | 0.031 | 0.4m | 13.2 | 0/24 |

Per-sample scores and timing for all 192 episodes:
`per_sample_timing.txt` in this directory.

**Notes:**

- The family differentiates models under the default agent: the react spread
  runs 0.292 to 0.404, about 3 stderr between the extremes, with a plausible
  ordering and neither floor nor ceiling effects. Adjacent pairs overlap at
  24 samples and 1 epoch.
- Deepagent compresses the spread to 0.337-0.412 and reorders the roster: it
  lifts the weakest react model most (qwen +0.106) and slightly lowers the
  strongest general model (sonnet -0.022), so under deepagent the family
  partly measures the scaffold rather than the model.
- Reproducibility: qwen react at 0.292 +/- 0.038 is consistent with the
  0.270 +/- 0.030 recorded for the same cell on 2026-07-29.
- Zero invalid samples across all 8 runs (192 episodes); every episode
  produced a parseable submission.
- qwen react is a wall-clock outlier (12.8 m, 274 k output tokens, mean
  138.6 s of agent time per sample) driven by provider-side HTTP retries and
  long reasoning, not by the eval; the same model under deepagent answered in
  20.8 s per sample.
