# Explanation of Terms

## Difficulty Estimates and Human Time Taken

Estimates of how long a task takes a human come from three sources, in
increasing order of reliability:

- **Informal**: a guess by the task developer, who has seen the solution.
- **Quality Assurance (QA)**: the time taken by a reviewer working through the
  task during QA, with some prior context on it.
- **Baseline**: the time taken by a domain expert with no prior context on the
  task, working it the way an agent would.

Where a family gives no estimate, no human has been timed on it.

## Score

Scores are floats. `0.0` means complete failure and `1.0` means the task was
solved to its full contract. Both families in this suite score continuously by
EVi, which gives full credit when a value lands inside the ground-truth range
and decays outside it, so a near miss is separated from a wild one.

A score of `NaN` means the run did not measure anything, because the host
environment was invalid rather than because the agent failed. Nan-aware
aggregation skips those samples.

## Expertise

The domains a task draws on, listed on each task in the family READMEs:
`general_reasoning`, `software_engineering`, `telecom_domain_knowledge`.
