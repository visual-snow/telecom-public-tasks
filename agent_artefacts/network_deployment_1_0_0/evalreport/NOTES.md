# Notes — network_deployment matrix run, 2026-07-30

- 4 models x {react, deepagent}, message-limit 50, sequential (Docker port
  collisions rule out parallel models). Runs launched from a shell script
  appending to one log; scores extracted from `.eval` headers.
- All 8 successful runs verified `open5gs-clean` in their log header. task.py
  was edited after the matrix completed (tools -> agent_tools import, sandbox
  literal -> "docker"); no matrix run is affected.
- The `-T agent=` parameter was added to task.py for this exercise. deepagent
  keeps the family's tools, instructions, and `finalize_config` submit tool,
  so scoring is identical across scaffolds. deepagent takes `instructions` as
  a plain string; passing react's `AgentPrompt` crashes placeholder expansion
  at runtime (found the hard way, fixed).
- Inspect grants the scoring phase `time_limit / 2` (inspect_ai
  `_eval/task/run.py`, `scoring_time_limit = time_limit / 2`). At
  time_limit=600 that is 300 s, and deploy-and-measure takes 135-300 s, so
  slow cold boots lose the sample. One sample lost (sonnet react,
  greenhouse-environment-monitoring, scoring span 302 s). Recommend
  time_limit=1200.
- Incidents: the first runner process was killed externally after the
  optimal_sla leg (cause unknown; relaunched with nohup and per-run docker
  teardown). Orphaned compose stacks were removed with a name filter scoped
  to `inspect-network_depl`; a later cleanup used the broader `inspect`
  filter and removed six stale `ddos_defense` containers from an unrelated
  project — scope cleanup filters to the family being run.
- Timing per sample lives in per_sample_timing.txt (agent span, scorer span,
  total). Scoring dominates wall clock ~4:1 over the agent phase.
