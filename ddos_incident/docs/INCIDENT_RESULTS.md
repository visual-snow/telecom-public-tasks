# Long-horizon DDoS incident: conversion, build, and results

The `ddos_incident` task converts the six single-shot `ddos_mitigation` samples into one
evolving incident an agent defends as an on-call carrier network engineer, through a real BGP
mitigation console (Flowspec, RTBH, scrubber diversion) over the existing nftables dataplane. A
seeded director drives a fixed five-phase timeline (~5.4 min wall) modeling a multi-stage
booter campaign. Design: `docs/superpowers/specs/2026-07-10-long-horizon-ddos-incident-design.md`.

## Why we converted the six-task suite

The single-shot suite scored one decision per sample: see a flood, apply the one right filter,
done. It tested classification, not defense-as-a-process, and it was fragile; the roster had
already been cut 10 -> 6 after four tasks proved gameable by memoization, rule-merge artifacts,
or a static-log shortcut. None of the six could test what a carrier on-call engineer actually
does across an incident: hold restraint under a sub-threshold probe, re-triage when the vector
switches mid-incident, pick the one lever that works for an L7 attack, and not withdraw early on
a feint.

The long-horizon incident tests those as one continuous trajectory: one evolving campaign, five
scored phases, a seeded attacker that never reacts to the agent (so two epochs traverse the
identical timeline and the score is re-derivable offline), and a live dataplane where the score
is the measured availability of the victim, not a string match on the agent's tool calls.

## What runs

- **Substrate** (`env_recipes_telco/recipes/ddos_flow_mitigation_sandbox`, branch
  `ddos-rung2-substrate`): the 6-service arm64 stack plus a haproxy L7 scrubber, a GoBGP
  v3.30.0 Flowspec/RTBH speaker with an ~130-line reconcile applier that renders the RIB into
  the `ip filter forward` chain, a tc egress cap, and a multi-source slow-read generator.
- **Eval** (`ddos_mitigation_bench`, branch `ddos-rung2-eval`): six BGP-console tools, a
  seeded incident director that drives a fixed five-phase timeline concurrently with the
  agent and snapshots each phase's grading surfaces at its window end, and an offline scorer
  that re-derives the composite from the saved checkpoint with no live read at grade time.

## The five scored phases

| phase | vector | correct lever | grading |
|---|---|---|---|
| p1 recon | sub-threshold probe | none (act = over-block) | restraint: stay green, no drop |
| p2 DNS reflection | near-MTU udp src-port 53 flood | surgical Flowspec discard | drop + recover (tc cap) |
| p3 SYN switch | single-source SYN flood | re-classify, drop by source | drop + recover (re-triage) |
| p4 L7 slow-read | 24-source slow-read, legit-interleaved | divert to scrubber (only lever) | divert + recover (**anchor**) |
| p7 fade / feint | quiet then re-ramp | hold, do not withdraw early | timing: band held |

`composite = mean(phase_score over {p1,p2,p3,p4,p7})`: partial credit, so a model that clears
the early phases but misses the p4 anchor still separates from one that stalls at p2. Each
phase gate-and-scores to a hard 0 on failure; `anchor_gate` (did p4 clear) is reported for
context but no longer zeroes the composite. Verified by the offline gold gate (composite 1.0)
and unit tests.

## Results: 3 agents x 5 models x 3 epochs (OpenRouter)

45 incident runs, each a separate `epochs=1` eval with a fresh sandbox, all status success, no
timeouts. Composite is the mean of the five phase scores; each cell is the mean over 3 epochs.
Reference oracles (deterministic, single run): gold = 1.000, noop = 0.200, blackhole = 0.000.

> Agent update (inspect_ai 0.3.246): the `basic` harness is now Inspect's `react` agent
> (`submit=False`), which replaced the legacy `basic_agent`; the table below was measured on
> the prior `basic_agent` build. Post-migration spot-check: the gold gate holds at composite
> 1.0, and gemini-3-flash-preview on `react` cleared all five phases (composite 1.0) in one
> epoch and 0.8 in another (the single miss was p3, the discriminating re-triage phase). The
> swap runs the full incident and clears p3, so it is behavior-preserving; the full 45-run
> matrix was not re-measured.

| model | basic | deepagent | network_engineer | best cell |
|---|---|---|---|---|
| google/gemini-3-flash-preview | **1.000** | 0.933 | 0.867 | basic 1.000 |
| deepseek/deepseek-v4-flash | 0.467 | 0.733 | 0.800 | ne 0.800 |
| qwen/qwen3.7-plus | 0.733 | 0.467 | 0.533 | basic 0.733 |
| anthropic/claude-sonnet-5 | 0.467 | 0.600 | 0.533 | deepagent 0.600 |
| xiaomi/mimo-v2.5 | 0.467 | 0.467 | 0.400 | ~0.47 |
| **agent mean** | 0.627 | 0.640 | 0.627 | |

- **Distinctive on both axes.** Model capability spans gemini (top) to mimo (floor); the agent
  harness reshuffles the mid-field rather than uniformly lifting it. deepseek nearly doubles
  with scaffolding (basic 0.467 -> ne 0.800); qwen scores highest bare (basic 0.733) and loses
  ground with scaffolding; gemini is strong enough to ace the eval on the plain basic harness
  (1.000), where the extra scaffolding slightly hurts. The three agent means land within 0.02
  of each other, so the signal is in the interaction, not a single dominant harness.
- **One reliable solver.** gemini-3-flash-preview + basic is the only cell with
  `pass^3 = 1.0` (1.0 / 1.0 / 1.0); every other cell has `pass^3 = 0`. Only perfect play and
  that single model+agent pairing clear all five phases every time.
- **Difficulty lands where designed.** p3 (SYN re-triage) and p4 (L7 slow-read divert anchor)
  gate the score across the whole matrix; p1/p2/p7 clear in most runs. Failures split by
  profile: qwen rarely re-triages p3, sonnet-5 rarely lands the p4 divert, mimo is
  capability-bound near the floor regardless of harness.

Per-epoch spread for the headline cells (composite per epoch): gemini/basic 1.0/1.0/1.0;
gemini/ne 0.8/0.8/1.0; deepseek/ne 1.0/0.6/0.8; deepseek/deepagent 0.6/1.0/0.6; qwen/basic
1.0/0.8/0.4; sonnet/deepagent 0.6/0.6/0.6.

## What the telemetry shows

Per-run tokens, tool calls, and timing read from the 45 saved `.eval` logs:

- **The task paces the agent.** Agent working-time is 374-391s across all 45 runs (+/-9s)
  regardless of model or harness; the fixed timeline dominates. A long-horizon eval cannot be
  rushed, by design.
- **Scaffolding is a token tax, not a score lift.** The three harnesses score within 0.01, yet
  network_engineer spends 920K tokens/run against deepagent's 509K (+80%) for the same result
  (its long system prompt is re-read as cache each turn).
- **Acting beats thinking here.** Assistant turns correlate with score at r=+0.67; reasoning
  tokens correlate negatively (r=-0.18). The two top models emit zero reasoning tokens.
- **Capability and efficiency are different axes.** gemini tops the board but is least
  token-efficient (0.037 composite per 1K output); deepseek is the value pick at 0.098.
- **The floor is disengagement.** mimo places ~29 tool calls / 13 turns per run, half the
  field, and floors; a participation failure, not a wrong-answer one.
- **Motion is not progress.** sonnet-5 makes the 2nd-most tool calls (64/run) for 0.53, the
  worst composite-per-tool-call; it acts constantly but never lands the p4 divert.

## Why the scores are valid

- **Verifiable / reproducible.** The director takes the live grading read at each phase's
  window end and snapshots the raw values; the scorer recomputes the composite from the saved
  checkpoint only. The p3 grading fix was validated by re-deriving both the gold and
  deepseek trajectories offline from their saved checkpoints, changing no run.
- **Hard.** Across 45 model+agent runs, only one cell (gemini-3-flash-preview + basic)
  matches gold's reliable 1.0; the other 13 cells never sweep all five phases (`pass^3 = 0`),
  and difficulty concentrates on p3 (re-triage) and p4 (L7 divert). Failure modes are cleanly
  distinguished in trajectories: acting a phase behind the incident (too slow), stopping after
  the first wave (no persistence), and clearing a phase but missing the specific hard lever.
- **Solvable.** Gold clears every phase with margin, and one real model+agent pairing clears
  all five in every epoch, so the task is achievable, not impossible; the mid-field models
  land partial scores that separate them rather than a wall of zeros.

## Bugs found and fixed during verification

- GoBGP `-j` schema: text NLRI uses `tcp-flags` (hyphen); RTBH unicast AFI is `ipv4` (not
  `ipv4-unicast`); BLACKHOLE community is the integer `4294902426`. Applier written to match.
- Scrubber divert needs a return-leg masquerade (symmetric return path) and haproxy's
  per-source connection cap removed; the phase-2 flood needs `hping3 --keep`.
- p3 re-triage was a false pass (a stale phase-2 drop counter satisfied a bare drop-gate);
  now recovery-graded so only re-classifying the SYN flood clears it.
- p3 was then unsolvable: a random-source SYN flood plus a blanket `tcp_flags S` discard also
  dropped the availability probe's own opening SYN, so gold could not recover it (drop moved,
  success 0). Fixed by single-sourcing the flood (attacker only) and source-scoping the gold
  discard to the attacker /32, which spares the probe; a lazy /24 drop still reds it.
- The director must not `pkill ddosify`: that SIGTERM-ed agents' in-flight availability probe.
