# network_deployment: latency-ceiling fix — design spec (pre-brainstorm draft)

Status: draft for a follow-up brainstorming session. Decisions marked LOCKED were
made in the 2026-08-02 session; forks marked OPEN are the session's agenda.
Companion spec: `2026-08-02-dataset-expansion-design.md` (the other half of the
MDE ≈ 0.05 goal).

## Problem

Every component of the v3 substrate (Open5GS 2.6.4, UERANSIM 4.2.0, iperf3,
probe) rides one Docker bridge on one host, so measured idle RTT over
`uesimtun0` is 0.7–1.1 ms no matter what the agent configures. Every sample's
SLA latency band minimum sits above that (tightest band 1.6–3.6 ms, loosest
170–350 ms), so the latency dimension of `compute_kpi_fit` is capped at
~0.09–0.24 by the undershoot penalty, and with worst-dimension dominance
(`0.75·min + 0.25·mean`) a booted sample with perfect goodput tops out at
0.24–0.33. The reference golden config scores 0.326. Nothing in the substrate
maps the agent's 5QI/QoS choices to actual packet treatment; the latency score
measures Docker physics, not the agent.

Consequences (measured, v3 matrix): model separation collapses onto boot count
(`score ≈ (boots/8) × ~0.25`), and the compressed range shrinks every effect
size by ~3×, which costs ~9× samples of statistical power (see companion spec).

## Goal

A correct configuration scores 1.0 per sample. The latency dimension becomes a
readout of the agent's QoS reasoning: the substrate gives packets the delay
treatment implied by the 5QI the agent itself configures, so in-band latency
proves the agent inferred the QoS class a real operator would.

## Locked decisions (2026-08-02 session)

1. **What latency proves: right QoS profile chosen.** Not hands-on path
   engineering (agent tuning qdiscs), not health-check-only. The agent's job
   and tool surface are unchanged; the substrate becomes QoS-sensitive.
2. **Two-sided SLA band stays.** The band's lower edge is an over-provisioning
   penalty: deploy a 10 ms-budget 5QI for a 170–350 ms soil-sensor scenario and
   measured latency lands under the floor and pays for it. The standards sweep
   (below) confirms no operator SLA contains a latency floor, so the paper must
   state the floor as our stipulated price on resource efficiency, not an SLA
   clause.
3. **Named open-source components only.** No hand-rolled shaping/scoring
   scripts whose numbers cannot be validated against a published source. The
   delay values must come from a standardized table, not invention.
4. **Explainability threshold.** The whole mechanism must fit in a paragraph a
   human can verify against the cited spec.

## Standards grounding (telco-corpus research, 2026-08-02)

- TS 23.501 §5.7.3.4: "The Packet Delay Budget (PDB) defines an upper bound
  for the time that a packet may be delayed between the UE and the N6
  termination point at the UPF." One-sided, explicitly.
- Table 5.7.4-1 assigns each standardized 5QI a single PDB scalar: 100 ms
  (5QI 1, 5), 10 ms (5QI 80), 5–10 ms (delay-critical GBR 82–85), etc. This
  table is the published, non-synthetic mapping from the agent's configured
  5QI to a delay value.
- GSMA NG.116 GST latency attribute: "maximum or worst-case one-way latency".
  CAMARA QoD: `max*` fields only. Vertical KPI tables (TS 22.104, 22.186,
  22.179, 22.282, 22.369): "Max E2E Latency", often at a percentile. No spec
  anywhere puts a lower bound on latency; "too fast" is never a violation.

## Design

### Mechanism (OPEN — the main agenda for the next session)

The environment reads the 5QI the agent configured (it already consumes the
agent's SMF/subscriber config to boot the network) and applies the
corresponding PDB-derived delay to the user-plane path. Two candidate
mechanisms, pending the research workflow's evidence (`wf_ff9e8bcb-cc3`,
agents: substrate-qos, ran-simulators, eval-scoring; results to be appended):

**Option A — kernel netem keyed on the configured 5QI.**
`tc netem` (iproute2, in-kernel) applies a fixed delay derived from the
TS 23.501 PDB of the session's 5QI, attached on the user-plane path (candidate
attachment points: UPF `ogstun`, gNB/UE veth; exact point must be verified
against UERANSIM's userspace GTP path so the delay is actually traversed by
probe traffic). No new images; `NET_ADMIN` is already granted to upf/gnb/ue.
Delay values are table lookups from a published standard; the only authored
artifact is the lookup itself.
- For: smallest diff, arm64-safe, boot time unchanged, explainable in one
  sentence ("the network delays packets by the delay budget of the QoS class
  you configured").
- Against: the delay is stipulated, not emergent; determinism is excellent but
  the radio is not being modeled.

**Option B — RAN simulator with emergent latency.**
Replace UERANSIM with srsRAN (gNB + srsUE over ZeroMQ virtual RF) or OAI
RF-simulator so latency emerges from radio-frame processing and responds to
numerology/scheduler configuration.
- For: latency is physically emergent, not stipulated; richer config surface.
- Against: component swap changes the agent's config surface and the eval's
  identity; arm64/Apple-Silicon feasibility and CPU cost unproven here; boot
  time likely worse; harder to explain and to hold deterministic.

**Decision criteria (agreed):** linux/arm64 images exist and boot on OrbStack;
boot time no worse than current; measured RTT tracks the agent's 5QI choice
monotonically; the mechanism is explainable in a paragraph; determinism
sufficient for a per-sample tolerance.

### Bands and delay must be co-derived (LOCKED principle, OPEN parameters)

The current per-sample bands were authored when nothing shaped traffic, and
they do not contain the PDB of the sample's expected 5QI. Concrete mismatch:
`hospital-surgery-robot` expects 5QI 80 (PDB 10 ms) but its band is
1.6–3.6 ms, so under PDB-derived delay the *correct* choice would fail. Fix:
re-derive every sample's latency band from the expected 5QI's PDB plus the
measured base RTT, using one stated rule for all samples. Open parameters for
the session:

- PDB is one-way UE↔N6; ping measures RTT. Rule needed: apply the delay
  per-direction and derive the band from ~2×PDB + base, or halve on the way
  in. One rule, stated once, applied uniformly.
- Real conformant networks deliver *below* PDB, not at it. Emulating delay
  = PDB models a worst-case-conformant network; emulating a stated fraction
  of PDB is arguably more real but adds a parameter to justify. Either way it
  is a stipulation and the paper says so.
- Band width around the derived center (tolerance for scheduler jitter and
  the undershoot/overshoot penalties' steepness) — pick so that adjacent
  5QI PDB values (e.g. 10 ms vs 100 ms) land unambiguously in/out of band.

### Scoring

`compute_kpi_fit` (EVi per dimension, `0.75·min + 0.25·mean`) is unchanged.
No renormalization, no ceiling constant: after the fix the golden config's
score defines the check (~1.0), not a divisor. The v3 scores are not
comparable with v4 scores and the findings/README must say so, as they already
do for the v1.x→v3 probe change.

### Side effects worth measuring (not designing for yet)

With emulated delays 10–100× larger than host-contention jitter, the latency
contamination that invalidates parallel sandboxes shrinks; boot starvation
remains. Sequential (`--max-sandboxes 1`) stays the rule until a controlled
comparison shows parallel runs score within tolerance — relevant to the
companion spec's runtime budget, measured after the mechanism lands.

## TDD contracts (standalone, before any Inspect wiring)

1. Boot health: all services healthy with an unmodified golden config.
2. Determinism gate: repeated ping runs on a fixed config vary within the
   band-width tolerance.
3. 5QI sweep: configuring 5QI 80 vs 5QI 9 (10 ms vs 100 ms PDB) moves
   measured RTT monotonically and lands each in its derived band.
4. Golden config per sample scores ≥ 0.95 end to end.
5. Wrong-5QI config (URLLC 5QI on an mMTC sample) lands below the band floor;
   missing QoS config lands above the max. Both directions penalized.

## Fidelity boundaries (flagged for sign-off, per recreating-eval-environments)

- Delay = f(PDB) is a stipulated worst-case-conformant network, not a radio
  model (if Option A wins).
- Fixed delay without stochastic jitter trades radio realism for the
  determinism gate.
- The band floor prices over-provisioning; no SLA document backs it and the
  paper states this.

## Out of scope

Dataset growth, epochs, paired reporting (companion spec). TCP/UDP probe
changes. Goodput dimension. Scaffold work.

## Success criteria

- Golden config scores ≥ 0.95 on every sample; ceiling line disappears from
  the README plot.
- A wrong-but-bootable 5QI choice scores measurably worse than the right one
  on the latency dimension alone.
- All five TDD contracts green on arm64/OrbStack, sequential sandboxes.
- One-paragraph mechanism description survives a cold read by a colleague.
