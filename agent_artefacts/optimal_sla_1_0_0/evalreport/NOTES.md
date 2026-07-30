# Notes — optimal_sla matrix run, 2026-07-30

- 4 models x {react, deepagent}, closed-book `dataset_full` (24 samples),
  message-limit 50 (task default is 8; none of the react runs needed more
  than the default, the override was applied for matrix uniformity).
- The `-T agent=` parameter was added to task.py for this exercise; both
  scaffolds submit through `submit_params`, so scoring is identical.
- Zero invalid samples in 192 episodes; the format-gate (`submit_params`
  rejects malformed strings) never ended an episode without a parseable
  submission.
- qwen react hit heavy provider-side HTTP retries (270 observed on the run
  display) and long reasoning chains; treat its 12.8 m wall clock as a
  provider artifact, not an eval property.
- deepseek is slowest per sample in both conditions (50.8 s / 90.4 s agent
  time) and scores highest; gemini is fastest (8.6 s) and mid-pack. Timing
  and score are not exchangeable signals here.
