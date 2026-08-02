# Findings — react vs deepagent matrix, v3.0.0 UDP scorer

Runs 2026-07-31 and 2026-08-01, all 8 samples, 1 epoch, models via OpenRouter,
one sandbox at a time. Logs: `logs/matrix-udp-react/` (six models) and
`logs/matrix-udp-deepagent/` (three models).

- Zero invalid samples in all eleven completed runs; every sample was scored.
  gpt-5.6-luna's input tokens are mostly cache reads. gpt-5.6-luna could not
  run under deepagent at all: OpenAI rejects the scaffold's tool schema
  (`invalid_function_parameters: Missing 'explanation'` on a deepagent
  planning tool) before any sample starts, so its react score stands alone.
- OpenRouter routes each call to an unnamed upstream provider, and
  provider-side quantisation or routing changes can move scores between runs,
  so the full model slugs are recorded while the upstream endpoints behind
  them are not.
- Boot competence separates the models: every booted sample lands its offered
  goodput in band, so the spread comes from how many networks boot at all.
  A model's score is roughly `(boots / 8) × ~0.25`.
- The matrix best is claude-opus-5 under deepagent, 0.208 with 6/8 boots (its
  react run booted 4/8), so the scaffold that costs gemini five submissions
  buys opus two extra working networks. kimi-k3 is scaffold-invariant like
  sonnet (0.133 deepagent vs 0.134 react, 4/8 boots both ways) at roughly
  double the wall-clock (55.8m).
- Measured idle latency (0.7–1.1 ms) sits below every sample's SLA floor, so
  the latency dimension caps booted samples near 0.25–0.34 by construction; a
  perfect config cannot score 1.0 on this substrate. The reference golden
  config scores 0.326.
- The scaffold effect from the v1.x matrix does not reproduce: under the
  bash/python contract deepagent's bookkeeping overhead costs gemini five
  non-submissions inside the 50-message budget (0.056 -> 0.013), leaves qwen
  at zero, and leaves sonnet unchanged (0.168 under both scaffolds, same 5/8
  boot count on a different sample mix).
- The 2026-08-01 deepagent arm survived three environment failures worth
  recording: two runs died to OpenRouter credit exhaustion mid-kimi (partials
  excluded, no samples recorded), and the Docker daemon (OrbStack) crashed
  between kimi and luna, wasting nothing but requiring a daemon restart.
- Parallel sandboxes both starve the compose boots and inflate measured
  latency, so scores from parallel runs are invalid, and the contaminated runs
  were excluded from the matrix.
- deepseek-v4-flash was interrupted mid-run and dropped from the roster.
