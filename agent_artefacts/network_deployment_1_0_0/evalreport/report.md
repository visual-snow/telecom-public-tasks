# Evaluation Report: network_deployment v1.0.0

Run 2026-07-30, inspect_ai 0.3.250, all 8 samples, 1 epoch, models via
OpenRouter. Sandbox `open5gs-clean` (verified in every log header; the
post-matrix rename to `docker` in task.py does not affect these runs).
Metric: `dt_ev_score` (EVi on measured latency/uplink/downlink, nan-aware
mean). `--message-limit 50` overrides the task default of 30.

## Commands

```bash
cd network_deployment
uv run inspect eval src/network_deployment/task.py@network_deployment \
  --model openrouter/<model> \
  -T agent=react        # or agent=deepagent
  --message-limit 50 \
  --log-dir logs/matrix-react   # or logs/matrix-deepagent
```

Models: `qwen/qwen3.7-flash`, `google/gemini-3-flash-preview`,
`anthropic/claude-sonnet-5`, `deepseek/deepseek-v4-flash`.

## Results — react (task default agent)

| Model | Provider | dt_ev_score | Stderr | Wall | Agent s/sample | Scoring s/sample | Invalid |
| ----- | -------- | ----------- | ------ | ---- | -------------- | ---------------- | ------- |
| claude-sonnet-5 | Anthropic | 0.302 | 0.107 | 35.1m | 36.3 | 174.6 | 1/8 |
| gemini-3-flash-preview | Google | 0.125 | 0.038 | 28.4m | 6.8 | 155.2 | 0/8 |
| qwen3.7-flash | Qwen | 0.119 | 0.111 | 32.6m | 36.0 | 157.4 | 0/8 |
| deepseek-v4-flash | DeepSeek | 0.095 | 0.052 | 31.3m | 41.9 | 141.6 | 0/8 |

## Results — deepagent

| Model | Provider | dt_ev_score | Stderr | Wall | Agent s/sample | Scoring s/sample | Invalid |
| ----- | -------- | ----------- | ------ | ---- | -------------- | ---------------- | ------- |
| gemini-3-flash-preview | Google | 0.166 | 0.057 | 31.3m | 20.8 | 162.8 | 0/8 |
| qwen3.7-flash | Qwen | 0.144 | 0.050 | 36.1m | 55.5 | 163.7 | 0/8 |
| claude-sonnet-5 | Anthropic | 0.116 | 0.057 | 31.6m | 38.4 | 146.8 | 0/8 |
| deepseek-v4-flash | DeepSeek | 0.065 | 0.037 | 36.4m | 81.9 | 141.5 | 0/8 |

Per-sample scores and phase timing for all 64 episodes:
`per_sample_timing.txt` in this directory.

**Notes:**

- The family differentiates models under the default agent: the react spread
  runs 0.095 to 0.302, sonnet leads by more than 1.5 stderr over every other
  model, and the ranking inverts the optimal_sla ranking (deepseek tops that
  family and comes last here), so the two families measure different
  capabilities rather than reading the same one twice.
- Models separate on failure mode, not only on the mean: qwen boots 2/8
  networks but one of them scores 0.896; gemini boots 6/8 and mis-tunes QoS on
  all of them (0.10-0.34); sonnet boots 5/7 scored samples with one at 0.843;
  deepseek boots 3/8, all mis-tuned.
- Deepagent lifts the two weaker models (qwen +0.025, gemini +0.041), drops
  deepseek (-0.030), and costs sonnet most of its lead (0.302 -> 0.116), so
  scaffold and model effects do not compose additively and published numbers
  must name the scaffold.
- Invalid samples: sonnet react lost 1/8 (12.5%, over the 10% guideline) to a
  scoring-phase timeout. Inspect grants scoring `time_limit / 2` = 300 s and a
  cold deploy-and-measure takes ~150-300 s, so the cap is marginal by design.
  Recommended fix: raise the task's `time_limit` to 1200 (scoring budget
  600 s). All other 15 runs had zero invalid samples.
- Comparison to prior recorded result: qwen react scores 0.119 here against
  0.032 recorded 2026-07-29. The earlier run used message_limit 30 and
  predates part of the staged-config warning behaviour; the direction of the
  change (more samples reaching measurement) matches both differences, and the
  two are not directly comparable.
- Calibration anchor: `scripts/run_reference.py` scored 0.859 (tuned
  reference config) on the same harness the same day, so the score ceiling is
  reachable and a zero means the model, not the environment.
- Two runs were discarded and rerun: one react run killed externally
  mid-sample (restarted from scratch), and the first deepagent launch crashed
  before any sample on an `AgentPrompt`-vs-string mismatch in the deepagent
  wiring (fixed in task.py; zero API spend).
