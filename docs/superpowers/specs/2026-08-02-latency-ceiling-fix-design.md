# network_deployment: latency-ceiling fix — design spec (pre-brainstorm draft)

Status: design approved section by section in the 2026-08-02 session
(mechanism, delay rule, greenhouse repair, scoring contracts, fidelity
boundaries all LOCKED). Evidence base: the four-agent research workflow
`wf_ff9e8bcb-cc3` (telco standards, substrate QoS, RAN simulators,
eval-scoring methodology). Remaining OPEN items are planning-level
parameters, not design forks. Companion spec:
`2026-08-02-dataset-expansion-design.md`.

## Problem

Every component of the v3 substrate (Open5GS 2.6.4, UERANSIM 4.2.0, iperf3,
probe) rides one Docker bridge on one host, so measured idle RTT over
`uesimtun0` is 0.7–1.1 ms no matter what the agent configures. Every sample's
SLA latency band minimum sits above that (tightest band 1.6–3.6 ms, loosest
170–350 ms), so the latency dimension of `compute_kpi_fit` is capped at
~0.09–0.24 by the undershoot penalty, and with worst-dimension dominance
(`0.75·min + 0.25·mean`) a booted sample with perfect goodput tops out at
0.24–0.33. The reference golden config scores 0.326.

The research sharpened the diagnosis into two facts worth stating separately:

- **The agent's entire QoS surface is inert by construction.** The Open5GS
  maintainer states the UPF does not support QoS enforcement or usage
  reporting and has no plan to (discussion #843; reconfirmed #2388, #3241,
  #3517): QER/URR rules arrive over N4 and are ignored. Nothing the agent
  writes for 5QI, session-AMBR, or flow MBR touches a single packet. The
  community's documented answer is Linux traffic control.
- **The 0.9 ms floor is UERANSIM's published property, not our bug.** UERANSIM
  implements L3 only ("PHY, MAC, RLC, PDCP is not implemented", its own
  feature wiki), simulating the radio over UDP:4997; testbed literature
  attributes ~0.5–1.3 ms to exactly this containerised datapath.

Consequences (measured, v3 matrix): model separation collapses onto boot count
(`score ≈ (boots/8) × ~0.25`), and the compressed range shrinks every effect
size by ~3×, which costs ~9× samples of statistical power (companion spec).
Under the Agentic Benchmark Checklist (arXiv 2507.02825, items II.8/II.9) a
dimension no oracle solver can pass makes the task **invalid, not hard** — the
strongest external statement of why this must be fixed rather than lived with.

## Goal

A correct configuration scores 1.0 per sample. The latency dimension becomes a
readout of the agent's QoS reasoning: the substrate gives packets the delay
treatment implied by the 5QI the agent itself configures, so in-band latency
proves the agent inferred the QoS class a real operator would.

## Locked decisions (2026-08-02 session)

1. **What latency proves: right QoS profile chosen.** Not hands-on path
   engineering, not health-check-only. The agent's job and tool surface are
   unchanged; the substrate becomes QoS-sensitive.
2. **Two-sided SLA band stays.** The band's lower edge is an over-provisioning
   penalty: deploy a 10 ms-budget 5QI for a 170–350 ms soil-sensor scenario
   and measured latency lands under the floor and pays for it. The standards
   sweep confirmed no operator SLA contains a latency floor (TS 23.501
   §5.7.3.4 defines the PDB explicitly as "an upper bound"; GSMA NG.116 GST
   is "maximum or worst-case"; CAMARA carries only `max*` fields), so the
   paper states the floor as our stipulated price on resource efficiency.
3. **Named open-source components only.** Delay values must come from a
   standardized table, not invention.
4. **Explainability threshold.** The whole mechanism must fit in a paragraph a
   human can verify against the cited spec.
5. **Scoring reads the deployed environment, never the trajectory.** The
   scorer measures the network the agent produced (live ping and iperf3
   through the UE tunnel) and nothing else: no transcript parsing, no grading
   of config text against an expected answer. The delay mechanism respects
   the same rule — the per-5QI treatment is the environment reacting to its
   own deployed state (the subscriber record, the established session, the
   config volume the services boot from), the way a real network's behaviour
   follows from its configuration, while every point the agent earns still
   comes from a measurement landing in band.
6. **Mechanism: Approach 1.** PDB-derived netem on N3/N6, the NIST 5gdeploy
   pattern, selected over the real-RAN and latency-under-load alternatives on
   the decision criteria below.
7. **Delay rule: 0.26 × PDB ± 34.6% as named, frozen calibration constants.**
   Adopted as the dataset's own recovered authoring rule; validated by the
   functional gates, not by citation; stated in the paper as a stipulated
   operator reference point.
8. **Greenhouse repair: re-band to [51, 105] ms, keep 5QI 72.** All eight
   samples fall under one uniform derivation; the high-latency band returns
   later as an NTN scenario family (companion spec).

## The dataset already encodes the delay rule (verified 2026-08-02, constants uncited)

Recomputed directly from `service_requests.json`, `annotations.json`, and
TS 23.501 Table 5.7.4-1: seven of eight samples have band center exactly
**0.260 × PDB(annotated 5QI)** with a **±34.6% half-span** (±38.5% on the two
tightest bands, one-decimal rounding) — 5QI 80 (PDB 10 ms) → 1.6–3.6; 5QI 84
(30 ms) → 5.1–10.5; 5QI 3 (50 ms) → 8.5–17.5; 5QI 70 (200 ms) → 34–70. A fit
this exact is a deliberate authoring rule, so a delay of ~0.26 × PDB of the
deployed 5QI lands every correctly-configured sample mid-band and a wrong 5QI
out of band.

**Status of the constants, stated plainly:** the PDB values are the only
cited quantities (TS 23.501). The 0.26 multiplier and the ±34.6% span appear
in no standard and are documented nowhere in the repo; they are the dataset
authors' unrecorded choices, recovered by measurement. v4 treats them as
**named, frozen calibration constants of the harness** (the
PDEAgent-Bench/SPECratio pattern from the scoring sweep): declared in the
operator README, published with the sensitivity of scores to their value, and
validated functionally — monotonic 5QI→RTT ordering, adjacent-band separation
greater than the measured noise floor, oracle and null anchors — rather than
by a citation the numbers do not have. In the paper's register they are a
stipulated operator reference point rather than a measurement. Open check for
planning, adopt-only-if-genuine: TS 23.501's notes split the PDB into AN and
CN components; if the corpus supports a split near this ratio the multiplier
inherits a partial anchor, and if not it stays a declared constant.

**Exception, resolved (LOCKED):** greenhouse-environment-monitoring is
annotated 5QI 72 (PDB 300 ms) but banded 170–350 ms, implying a ~1000 ms
budget no standardized 5QI carries — under the adopted rule the correct
answer would fail, the ABC invalid-not-hard condition. Decision: keep 5QI 72
and re-band to **[51, 105] ms** (0.26 × 300 ± 34.6%). A genuinely
high-latency sample returns later as an NTN scenario family in the companion
spec, where the delay comes from stated orbital geometry rather than a
stretched 5QI.

Remaining for planning (parameters, not forks): where the delay attaches
(one leg carrying the full 0.26 × PDB vs both directions at half each), the
classifier key's concrete form, and the AN/CN-PDB corpus check that could
lend the multiplier a partial anchor.

## Design

### Mechanism (LOCKED 2026-08-02: Approach 1 adopted)

**Approach 1 — declared PDB-derived transport emulation (ADOPTED).**
`tc` prio bands + `netem` delay on the user-plane path, classifier keyed on
the agent's configured QoS, delay = 0.26 × PDB from Table 5.7.4-1. This is
the NIST 5gdeploy pattern verbatim (`--set-netem='n3 | gnb* | upf* | delay
10ms'`, `--set-dscp=...` rendered into tc/u32/iptables-mangle rules), used by
a national metrology lab across Open5GS/free5GC/OAI; Magma (LF, deployed by
operators) ships the same shape as HTB classes keyed on QCI/AMBR, and IETF
draft-cbs-teas-5qi-to-dscp-mapping gives the canonical 5QI→DSCP grouping the
transport uses in production. Realism argument: TS 23.501 defines PDB as a
UE-to-UPF budget and real transport enforces its share by mapping 5QI to
per-hop behaviours with their own queues — the environment adds the delay
budget the missing radio+transport legs would carry, at the values the
standard publishes.
- Hard constraint from upstream: attach on N3 (GTP-U, UDP 2152) or N6, never
  on UERANSIM's radio-sim UDP:4997 link or the SCTP N2 link — netem there
  crashes the UE at >300 ms and breaks NAS timers (UERANSIM issue #522).
- Per-QFI tc classification does not exist for veth-carried GTP-U (tc-flower
  `gtp_opts` needs kernel gtp netdevs), so the classifier falls back to
  UE-subnet/DNN or DSCP set at the UPF — a stated modelling choice.
- arm64: kernel-side, zero image changes, boot time unchanged. Smallest diff,
  one-sentence explanation, agent contract untouched.
- Variants surfaced by research, same family: per-slice UPF containers with
  fixed published transport profiles selected by Open5GS's own S-NSSAI/DNN
  UPF selection (pure upstream code path, GSMA NG.116 NEST framing); packaging
  the impairment via a named tool (Pumba is multi-arch and one container;
  tcconfig is pip-installable) if raw tc lines feel like custom scripting.

**Approach 2 — real RAN in the loop: OAI gNB + nrUE over RFsimulator.**
Empirically validated on this exact host during research (OrbStack, native
arm64, `oaisoftwarealliance/oai-gnb:2026.w31` + `oai-nr-ue:2026.w31`): boots
end to end, tunnel RTT means 2.1–18.6 ms across bring-ups — inside the
2–100 ms bands where UERANSIM's 0.9 ms cannot reach — at ~3.5 extra cores and
~1.3 GB. The decisive negative result: **latency did not respond to gNB
config knobs beyond noise** (TDD period doubling moved ~0.2 ms against ±2 ms
run-to-run drift; RFsim is not real-time bound, so per-slot wall-clock tracks
host CPU), and a wrong `min_rxtxtime` crashes the UE rather than degrading
it. So a real PHY/MAC buys an honest in-band *base* latency but not a 5QI
*gradient*, and run-to-run drift eats into the determinism gate. The only
stack exposing per-5QI scheduler behaviour (`qos.yml`: `pdb_enabled`,
`gbr_enabled`, priority weights) is srsRAN/OCUDU — which publishes no arm64
images (source build; project archived 2026-06 and continued as OCUDU under
LF), and its srsUE is maintenance-mode. NTN mode (both stacks, Rel-17) is a
legitimate augmentation: propagation delay as first-class config (~239 ms
one-way transparent GEO), the one non-netem route to a 170–350 ms band.

**Approach 3 — latency under load (bufferbloat as the mechanism).**
An HTB shaper sized from the agent's session-AMBR plus a concurrent
ping+iperf3 probe: an under-provisioned AMBR queues and drives loaded RTT up
by tens–hundreds of ms, a right-sized AMBR with sane AQM keeps it flat. No
lookup table at all; latency-under-load is the metric operators and
regulators actually use (RRUL exists because idle ping is a known-useless
proxy). Costs a scorer change (concurrent probes, loaded-RTT statistic) and
measures AMBR sizing rather than 5QI choice, so it complements rather than
replaces Approach 1. The eUPF swap (eBPF UPF, aarch64-listed, XDP generic
mode) belongs to the same family on the goodput axis: it enforces the QER the
agent's config already generates via the real 3GPP N4 path, turning the
goodput dimensions from free into earned — the single most faithful change
available, flagged for the session as a candidate second phase.

**Ruled out on research evidence:** Containernet/ComNetsEmu (replaces
docker-compose, breaking the Inspect sandbox contract; x86-bound tooling);
ns-3 5G-LENA / Simu5G bump-in-the-wire (full environment rewrite for the best
gradient story — prohibitive); OAI nFAPI L2 sim (out-of-tree proxy, no
published deployment or arm64 path); importing Magma's QoS manager wholesale
(coupled to its gateway stack); gtp5g kernel module (out of reach on
OrbStack); raw min-max normalization over observed model scores (retroactive
score changes, hides the cap — from the scoring sweep).

**Decision criteria (agreed, unchanged):** linux/arm64 works on OrbStack;
boot time no worse than current; measured RTT tracks the agent's 5QI choice
monotonically; explainable in a paragraph; deterministic within the band
tolerance. Against these, Approach 1 is the only one that passes all five
today; Approach 2 currently fails the gradient and determinism criteria on
empirical evidence; Approach 3 passes but answers a different question.

### Scoring (updated with the methodology sweep)

`compute_kpi_fit` (EVi per dimension, `0.75·min + 0.25·mean`) is unchanged.
No renormalization constant: after the fix, full credit is attainable in the
environment itself, which the scoring research identifies as the honest end
state (reference-normalization à la RE-Bench and calibration thresholds à la
PDEAgent-Bench/KernelBench/SPECratio are the published alternatives if the
substrate ever caps a dimension again; dimension-tuple reporting à la
NetAgentBench is the fallback if a dimension must be demoted to diagnostic).
Two practices adopted from the sweep regardless of mechanism:

- **Oracle and null anchors every release** (ABC items II.9/III.13, and
  Anthropic's eval-engineering guidance): the golden config must score ≥0.95
  and a do-nothing run 0.0, both re-measured on the same host whenever
  images, host, or topology change — the golden score is re-measured, never
  quoted.
- **Noise-floor gate before trusting the dimension** (the SWE-Perf
  std/signal pathology): measure repeated-run RTT noise on fixed configs and
  require adjacent 5QI bands to be separated by more than it, otherwise the
  dimension measures host load, not the agent.

The v3 scores are not comparable with v4 and the findings/README say so, as
they already do for the v1.x→v3 probe change.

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
3. Noise-floor gate: adjacent 5QI band separation exceeds measured
   repeated-run RTT noise (std/signal reported).
4. 5QI sweep: configuring 5QI 80 vs 5QI 9 (10 ms vs 100 ms PDB) moves
   measured RTT monotonically and lands each in its derived band.
5. Oracle anchor: golden config per sample scores ≥ 0.95 end to end.
   Null anchor: do-nothing run scores 0.0.
6. Wrong-5QI config (URLLC 5QI on an mMTC sample) lands below the band floor;
   missing QoS config lands above the max. Both directions penalized.

## Fidelity boundaries (signed off 2026-08-02)

- Delay = f(PDB) is a stipulated worst-case-conformant network, not a radio
  model (Approach 1). The netem man page's own `slot` parameter is documented
  as "a crude approximation of bursty MACs such as DOCSIS, WiFi, and LTE" —
  the upstream warrant for netem as a radio stand-in, cited, not oversold.
- Classifier granularity: per-QFI matching is not available on this substrate;
  UE-subnet/DNN or DSCP-based classification is the stated modelling choice.
- Fixed delay without stochastic jitter trades radio realism for the
  determinism gate.
- The band floor prices over-provisioning; no SLA document backs it and the
  paper states this.
- Open5GS's QoS-inertness is upstream fact, not our simplification; the
  environment adds the treatment the standard specifies but Open5GS omits.

## Out of scope

Dataset growth, epochs, paired reporting (companion spec). Goodput-dimension
enforcement (eUPF) beyond flagging it as a candidate second phase. Scaffold
work.

## Success criteria

- Golden config scores ≥ 0.95 on every sample; ceiling line disappears from
  the README plot; do-nothing run scores 0.0.
- A wrong-but-bootable 5QI choice scores measurably worse than the right one
  on the latency dimension alone, by more than the measured noise floor.
- All TDD contracts green on arm64/OrbStack, sequential sandboxes.
- One-paragraph mechanism description survives a cold read by a colleague.
