# Uncertainties — optimal_sla matrix run, 2026-07-30

- One epoch: adjacent models overlap within ~1 stderr; only the react
  extremes (qwen 0.292 vs deepseek 0.404) separate cleanly. The published
  retrieval-condition caveat (per-sample movement larger than the aggregate)
  applies to scaffold comparisons too.
- OpenRouter provider routing is not pinned; upstream endpoint changes could
  move scores between runs.
- The deepagent qwen lift (+0.106) has not been traced to a mechanism
  (structured planning vs simply different prompt framing); an ablation with
  deepagent's memory/planning tools disabled would separate those.
- Message-limit 50 was applied to both conditions for uniformity, but react
  episodes fit comfortably in the default 8; the effect of the larger limit
  on react, if any, was not isolated.
