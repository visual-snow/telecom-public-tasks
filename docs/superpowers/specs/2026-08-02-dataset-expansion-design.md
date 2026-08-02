# network_deployment: dataset expansion for MDE ≈ 0.05 — design spec (pre-brainstorm draft)

Status: draft for a follow-up brainstorming session. Depends on the ceiling
fix (`2026-08-02-latency-ceiling-fix-design.md`) landing first: the ceiling
fix multiplies every effect size ~3×, and scenario bands must be derived under
the new PDB rule, so scenarios authored before it would need re-deriving.

## Goal (LOCKED, 2026-08-02 session)

The eval should detect a 5-point move on the [0,1] score at 80% power,
α = 0.05 two-sided, with paired analysis: MDE ≈ 0.05 absolute. Today's eval
detects ~0.20 unpaired / ~0.14 paired, which separates "boots most networks"
from "boots almost none" and nothing finer.

## Power analysis (Miller, arXiv:2411.00640, on the v3 matrix numbers)

Observed stderr ≈ 0.050 at n = 8 implies per-sample σ ≈ 0.14.

| Comparison | MDE at n=8 |
| --- | --- |
| Unpaired | 0.198 |
| Paired, ρ = 0.3 | 0.166 |
| Paired, ρ = 0.5 | 0.140 |
| Paired, ρ = 0.7 | 0.109 |

Required n for Δ = 0.05: ~126/model unpaired, ~63 paired at ρ = 0.5. One
extra boot moves the mean by 0.031, so n = 8 is quasi-binary boot counting.

**Planning caveat:** σ and ρ will change once the ceiling fix spreads booted
samples over [0,1] instead of clustering near 0.25. The numbers above set the
planning envelope (order 60–130 scenarios); re-derive both from a pilot run on
the fixed substrate before freezing the target count.

## Design areas (OPEN — agenda for the session)

### 1. Where scenarios come from

Constraint carried over: SLA bounds and expected 5QIs must be derived from
named published sources, not invented, matching the current annotations'
`relevant_specs` style. The research workflow found the existing bands already
follow an implicit rule — 0.26 × PDB(annotated 5QI) ± 35% for four of the five
distinct 5QIs — so new scenarios declare that rule explicitly and derive their
bands from it (companion spec). One inherited defect to fix before expansion:
greenhouse-environment-monitoring is annotated 5QI 72 (PDB 300 ms) but banded
170–350 ms, implying a budget no standardized 5QI carries; scenarios needing
hundreds of milliseconds legitimately are NTN scenarios (Rel-17 propagation
delay as first-class config, ~239 ms one-way transparent GEO), which both OAI
and srsRAN/OCUDU support if that scenario family is wanted. Candidate methods,
not mutually exclusive:

- **Catalog-derived.** Mine the vertical KPI tables the standards sweep
  surfaced (TS 22.104 cyber-physical, TS 22.186 V2X, TS 22.179 mission
  critical, TS 22.282, TS 22.369) plus GSMA NG.116 GST examples and 5G-ACIA
  use cases. Each scenario cites the row it descends from; bounds derive from
  the cited KPI plus the PDB rule. Slowest, strongest provenance.
- **Parametric grid.** Service class (URLLC/eMBB/mMTC) × domain × difficulty,
  with spec-derived bounds per cell; scenario prose authored to fit the cell.
  Fast, uniform coverage, weaker per-scenario provenance.
- **LLM-drafted, spec-vetted.** Draft scenario prose at scale, then a human
  (or the catalog) pins each to a spec row before admission. Fastest, needs a
  stated vetting gate to stay defensible.

### 2. Composition and balance

- Service-class mix: v3 is skewed (URLLC-heavy among bands). Decide the
  URLLC/eMBB/mMTC split and 5QI coverage (delay-critical GBR 82–85, GBR 1–4,
  non-GBR 5–9, 80) so no single 5QI dominates what the eval measures.
- Difficulty distribution: keep the `knowledge_recall` bottleneck as the
  design center or introduce planned bottleneck variety (`config_synthesis`,
  warning handling), stated per scenario as today's annotations do.
- Keep 2–3 held-out scenarios as canaries, consistent with repo practice.

### 3. Statistics and reporting

- Paired analysis per Miller: per-scenario score differences per model pair,
  Holm correction across the roster's pairs (the sibling paper's procedure;
  the eventual §Statistical approach writes itself from this choice).
- Epochs: boot flakiness is within-sample noise, so K > 1 epochs shrink the
  σ²within/nK term cheaply on existing scenarios. Decide K (2–4) against the
  runtime budget; K also feeds pass^k-style reporting if wanted.
- ρ (sample-difficulty correlation between models) is measurable from the v3
  logs now; measuring it sharpens the required-n estimate before committing
  to a scenario count.

### 4. Runtime and cost budget

Sequential sandboxes run ~3–4 min/sample: 100 scenarios ≈ 6 h per
model×scaffold×epoch, so a 6-model react panel at K = 2 is ~3 days of
wall-clock. Levers, in preference order: re-test parallel sandboxes after the
ceiling fix (emulated delay dwarfs contention jitter; boot starvation must be
re-measured — see companion spec side effects), prune the roster for routine
runs, cap K for expensive models. OpenRouter credit exhaustion killed two v3
runs mid-flight; budget checks belong in the run procedure, not in hope.

## Out of scope

Substrate and scoring changes (companion spec). Scaffold changes. The v1/v3
score comparability question (already settled: not comparable).

## Success criteria

- Measured MDE (paired, on the fixed substrate, at the chosen n and K)
  ≤ 0.05, reported with the same machinery the README publishes.
- Every scenario carries a spec citation for its bounds and expected 5QI.
- A full-roster run fits the agreed wall-clock/credit budget.
- The scores plot separates at least three roster tiers with non-overlapping
  intervals, where v3 separates two.
