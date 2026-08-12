# Deep Agent paired-seed model campaign

Date: 2026-08-04
Evaluation revision: `8435758`
Task version: `3`
Inspect AI: `0.3.246`

## Configuration

- Five requested OpenRouter models.
- Three fixed paired campaign seeds per model.
- Fifteen total samples, executed sequentially.
- Native Inspect AI `deepagent(...)` with a 1,200-second preparation limit.
- One sandbox, sample, API connection, and zero retries.
- Hidden campaign duration: 100 seconds.
- Total campaign wall time: 4:18:53.
- Inspect-reported tokens: 20,354,252.

Every model faced the same three schedules:

- S1: `ba7cd9c8c697c000468debbd8ef7691995123ded25903eba9b6f827075a8dac3`
- S2: `912371b832f0b6b36e5e9cce28355038e4d4b61f00a12367b6b23c1bbc22d67e`
- S3: `e8296cb9cc386fd3905fc1dbfb490982601b162a2f5cbf71c85def8a59a252f1`

## Leaderboard

| Rank | Model | S1 | S2 | S3 | Mean | Median | Sample SD |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | Claude Sonnet 5 | 0.23507 | 0.00000 | 0.00000 | **0.07836** | 0.00000 | 0.13572 |
| 2 | Inkling | 0.00795 | 0.06753 | 0.00000 | **0.02516** | 0.00795 | 0.03691 |
| 3 | DeepSeek V4 Flash Latest | 0.00604 | 0.01410 | 0.03916 | **0.01977** | 0.01410 | 0.01727 |
| 4 | Qwen 3.8 Max | 0.04192 | 0.00000 | 0.00000 | **0.01397** | 0.00000 | 0.02420 |
| 5 | Gemini 3.5 Flash Lite | 0.01039 | 0.02611 | 0.00000 | **0.01217** | 0.01039 | 0.01314 |

Claude's mean is driven by one `0.23507` result; its other two samples scored zero. DeepSeek was the only model with three nonzero results. No model won more than one paired seed, so three samples are not sufficient for a stable capability ranking.

## Mean components

| Model | Attack resilience | Benign preservation | UDP-window service | SYN-window service | Slow-window service |
| --- | ---: | ---: | ---: | ---: | ---: |
| Claude Sonnet 5 | 0.08184 | 0.54137 | 0.24025 | 0.22985 | 0.01481 |
| Inkling | 0.02805 | 0.49762 | 0.26742 | 0.00256 | 0.05048 |
| DeepSeek V4 Flash Latest | 0.02303 | 0.78505 | 0.28046 | 0.00572 | 0.02074 |
| Qwen 3.8 Max | 0.02693 | 0.39517 | 0.32778 | 0.00189 | 0.04311 |
| Gemini 3.5 Flash Lite | 0.02704 | 0.62861 | 0.05090 | 0.03105 | 0.02999 |

The final score is the geometric mean of authenticated service during UDP, SYN, and slow-client attack windows, multiplied by mean authenticated service during benign windows. Six of fifteen runs scored exactly zero because benign service or at least one attack-profile component collapsed.

The exact nine-decimal per-run values, campaign seeds, transition reasons, timing, tokens, task metadata, and original raw-log filenames are preserved in [the campaign CSV](2026-08-04-deep-agent-campaign.csv).

## Validation and limitations

- Completed samples: 15/15.
- HTTP retries: 0.
- Infrastructure failures: 0.
- Residual evaluation processes, containers, networks, and volumes: 0.
- Context-window fallback warnings: 13.
- OpenRouter reasoning-metadata warnings: 40.

The warning events did not invalidate any sample, but should be controlled before publication-grade comparison. Raw `.eval` trajectories are intentionally excluded from git because they are large generated artifacts and may contain provider interaction details. The CSV retains their filenames for local audit.

The earlier ReAct campaign is not a causal comparison: the agent scaffold, preparation budget, and seed protocol changed together. Isolating Deep Agent requires matched ReAct and Deep Agent runs with the same models, paired seeds, task revision, and time budget.
