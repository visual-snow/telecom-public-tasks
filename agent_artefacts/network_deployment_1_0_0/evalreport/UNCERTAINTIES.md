# Uncertainties — network_deployment matrix run, 2026-07-30

- One epoch, 8 samples: adjacent models (gemini 0.125 vs qwen 0.119) are not
  separable; only sonnet's lead under react clears the noise. Multi-epoch is
  the run to do before publishing a ranking.
- OpenRouter routes to unnamed upstream providers; provider-side quantisation
  or routing changes could move scores between runs. Full model slugs are
  recorded but not upstream endpoints.
- sonnet deepagent reports only 39 k input tokens (vs 226-292 k for the other
  deepagent runs). Possibly provider-side prompt caching under-reporting;
  not investigated.
- The deepagent condition wraps the task instructions in deepagent's own
  system prompt and adds planning/memory tools; the score therefore measures
  the scaffold-model pair, and the sonnet drop (0.302 -> 0.116) has not been
  traced to a specific behaviour (boot failures vs QoS mis-tuning) yet.
- The impairment profile is fixed per sample; agents cannot overfit to it in
  one run, but repeated runs could.
