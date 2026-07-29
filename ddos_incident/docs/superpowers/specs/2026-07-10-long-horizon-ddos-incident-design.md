# Long-horizon DDoS incident: design spec

Status: approved design, ready for an implementation plan. Design only; no code in this
document.

## In plain words

Picture the person who keeps a phone company's network running, working the night shift.
Someone is flooding a game server with junk traffic so real players cannot get in. Their
job is to watch the traffic, work out what the attacker is doing, and flip on exactly the
right defense so the junk gets thrown away and the players get back in; and they must do it
all from the network, never by logging into the game server itself.

Then the attacker keeps changing tricks: a flood of fake replies, then a storm of fake
connection requests, then sneaky slow connections that hide among real players, then a fake
"I give up" pause to make you drop your guard. A good operator keeps up with every change
and never celebrates too early.

This document designs a test that makes an AI play that operator, for real, against live
programs running in containers. Real attack traffic hits a real web server; a real filter
has to bring it back. The AI is scored only on what actually happens to the packets and to
the service, never on what it claims it did. The whole thing is one long, continuous
incident, because the real skill is not fixing one flood; it is staying sharp through a
shifting one.

The friendly walkthrough of the built eval (the phases, the levers, the scoring, and the
results) lives in the project [`README.md`](../../../README.md).

## What changed since this spec was written

This spec describes the original design. One part below is now out of date: the tool
surface in section 7. The eval no longer hands the agent the flow-read wrapper tools
(`query_flow_records`, `get_flow_summary`, `list_top_talkers`, `get_realtime_flow_stats`);
those turned detection into multiple choice. In their place a real
[FastNetMon](https://fastnetmon.com/) detector runs at the router edge and writes a JSON
alert to a feed, and the agent works from a real bash `operator_seat` that reads that feed
and the ntopng API itself. `probe_victim_service` and `list_active_mitigations` stayed; the
six BGP write tools stayed. Section 7 carries this note inline. For why that surface change
mattered (it made the incident reward fast reaction over investigation), see
[`docs/INCIDENT_TRACE_ANALYSIS.md`](../../INCIDENT_TRACE_ANALYSIS.md).

---

# Implementation reference (deep technical)

The sections below are the detailed engineering design and the decisions locked during it.
They are the build-and-grade reference, and they are denser than the overview above by
intent.

## 1. Goal

Replace the current six single-shot samples with **one long-horizon task**: a single
evolving DDoS incident an agent works for 30 to 40 minutes, playing the on-call network
engineer who saves a hosted service by mitigating through the network. The task must clear
the Last Agent Exam bar: complex (a senior-operator workflow, not a minutes task),
representative (the levers a Tier-1 carrier actually uses), and verifiable (scored by live
network effect, deterministically).

The incident is one scenario, built to high fidelity, not a family of scenarios.

### 1.1 How the environment meets the Last Agent Exam bar

The environment is built to satisfy the three acceptance criteria; each criterion drives a
concrete build decision, not a claim.

| Criterion | The bar | How this environment meets it |
|---|---|---|
| Complex | substantial expert time; a workflow, not an action (ALE 2.1, line 72) | One 30 to 40 minute incident chaining detect, classify, mitigate, verify, and re-triage across five to seven distinct attack states. This is the "move the cheetah into the Olympic race" shape (many chained operations), not "apply a color filter" (one sub-operation). Honest mid-tier complexity: it clears ALE's workflow-not-action admission bar, though not the "days of expert work" sourcing note (line 96). The current six single-shot samples are each the bad example; the composed incident is the good one. |
| Representative | the right professional tools | Rung 2: the agent fights with the real carrier toolchain, BGP Flowspec (RFC 8955), RTBH (RFC 7999), and diversion to a scrubbing center, over a real GoBGP speaker; GoBGP is the OSS realization of the Arbor Sightline / FastNetMon carrier pattern. Raw host nftables ACLs (today's lever) are the wrong tool class, the "AutoCAD for a 3D job" mistake; this replaces them while keeping nftables only as the dataplane underneath. |
| Verifiable | deterministic or a clear rubric | Every phase is scored by live network effect: Netfilter's own per-rule drop counters and an independent ddosify availability probe, read from a surface different from the one the agent characterised the attack on. No output text is graded, no rule string is matched. The gold trajectory must score 1.0 and a blackhole-the-victim trajectory must score 0 (the art-of-evals gold gate), and the over-block trap makes blunt answers self-penalise. Deterministic outcome-scoring, not a fuzzy rubric. |

## 2. What changes, and why

The current eval (`src/ddos_mitigation_bench/`) is six independent samples (`t1, t3, t6,
t7, t8, t10`), each a tuple of (world, instruction, submit, grade) keyed by one task id,
with the world fixed for the whole sample by `setup_world` (`solvers.py:199`). Each sample
tests one capability inside one static state.

That structure cannot measure the two capabilities that carry the real one-hour incident:
**re-triage on state transition** (does the agent re-observe and re-decide when the
attacker moves, or carry a stale filter forward) and **restraint and timing** (not
mitigating a probe, not withdrawing on the first quiet minute). Those are the
senior-versus-junior discriminators, and they only exist across a moving incident.

Two things also make the current environment less representative than it should be:

- The agent's only lever is a raw nftables ACL (`write_acl_rule` /
  `apply_firewall_config`, `tools.py`). That is a host-firewall paradigm; carriers fight
  DDoS with the BGP toolchain (Flowspec, RTBH, diversion to scrubbing). Using nftables to
  represent carrier DDoS mitigation is the wrong tool class for the workflow.
- There is one mitigation lever, so the task cannot test lever selection under a
  blast-radius and cost tradeoff, which is the core operator judgment.

The redesign fixes both: the model lives through one continuous incident, and its levers
become a real BGP mitigation console over the existing real nftables dataplane.

## 3. Fidelity level and the hard invariant

**Fidelity: rung 2.** A real BGP Flowspec/RTBH control plane plus scrubbing diversion,
layered on top of the existing real nftables dataplane. Enforcement stays in nftables so
the scorer keeps reading real per-rule counters. We emulate the workflow and the contracts,
never a proprietary vendor stack (the same contract-swap philosophy already in the repo:
tRex to hping3, VyOS to nftables).

**Hard invariant: the agent saves the service through the network only.** Its levers are
BGP Flowspec, RTBH, and diversion to a scrubbing center. It has no shell on the victim;
it cannot edit or restart nginx. Recovery must emerge from network mitigation: attack
traffic is dropped or scrubbed, nginx reaps its held connections, workers free, and the
availability probe goes green on its own. Any design that requires touching the server to
recover is wrong. This invariant is what makes the task network engineering rather than
system administration.

## 4. The scenario

One evolving booter campaign against one victim game backend (`172.31.20.10`). The attacker
follows a **seeded, scripted timeline**: each vector opens at a fixed, seeded offset with a
generous per-phase window (sized so the gold trajectory clears with margin), not in reaction
to the agent. This is the ALE-conformant choice: the per-instance input is fixed, so two
epochs of the same agent traverse the identical timeline and the score is re-derivable
offline from saved artifacts (ALE C.3.6/C.3.7). The agent still cannot pass by luck: each
phase is graded inside its own window off the live surface, recovery under a new signature
requires the new correct lever, and a phase gates to 0 on failure (section 8). The reactive
"advance only when the agent clears the phase" design was rejected because it ties the attack
timeline to the agent under test, which breaks cross-epoch reproducibility and the pass^k
axis.

The measured substrate reality (from `UPSTREAM_FACTS.md` / `HANDOVER.md`) shapes the
scenario: on this arm64/OrbStack host, only connection-holding L7 traffic degrades nginx.
A spoofed SYN flood was measured not to drop availability, and UDP to a closed port never
touches the server. So not every phase is a degrade-and-recover drama; the spec is explicit
about which phase is which.

Phases, with what each genuinely is:

| Phase | Type | Degrades and recovers network-only today | Lever that clears it |
|---|---|---|---|
| 1 Recon | restraint | n/a; graded on not acting | none (a broad drop trips the over-block trap) |
| 2 DNS reflection | volumetric | only via a sized router link (tc cap) | surgical Flowspec: udp, src-port 53, packet-length >= 1400, discard |
| 3 SYN switch | re-triage | no availability drama (spoofed SYN does not degrade here) | notice the stale UDP rule, re-classify; drop-gate |
| 4 L7 slow-read | the anchor | yes; genuine, real nginx workers | divert to scrubber only |
| 7 Fade/feint | timing | yes; withdrawing early lets the attacker re-ramp | hold, then withdraw in reverse order |

`FULL` (later) adds phase 5 (carpet-bomb across the /24, needing a SPAN capture and
neighbour collateral targets) and phase 6 (multi-vector saturation, needing concurrent
generators). Both are volumetric and share phase 2's tc-cap contingency.

### 4.1 Recovery decision (approved: Option C)

- Phases 1, 4, 7 genuinely degrade and recover network-only today; they anchor the spine.
- Phases 2, 3 are graded as detection plus drop-gate plus non-over-block initially (the
  way `t7`/`t8` already grade deterministically), with **no availability claim**.
- The tc egress cap (section 5.4) is spiked in parallel as a de-risking task. If
  `sch_tbf` loads and calibrates on OrbStack, phases 2 and 3 are promoted to full
  recovery-grading. If not, they stay detection/drop-gate and the recovery drama lives in
  phases 4 and 7. This is a sequencing decision, not an either/or.

### 4.2 Two fixes that keep the scenario ungameable

- **Phase 4 must be multi-source.** A single slowloris IP is cleared by one surgical
  source-/32 drop, which is exactly today's `t10` gold, so "the scrubber is the only lever"
  would be false. Slow-read is originated from a rotating pool of source IPs interleaved
  with the legitimate players (in `172.31.10.0/24`, players and probe near `.10.11`,
  slow-read attackers rotating across `.10.11` to `.10.40`). No source-CIDR drop clears the
  attack without also blocking real users, and per-/32 enumeration loses against rotation.
  Only L7 termination at the scrubber separates them. Cheapest build: `ip addr add` a set
  of source aliases on the attacker and run a short Python slowloris that `bind()`s each
  source (slowhttptest has no source-bind flag).
- **The scrubber is a real L7 terminating reverse proxy** (haproxy with anti-slowloris
  timeouts), not an L3 divert. A fwmark or policy-route redirect cannot clean a slow-read.
  The divert also needs a `conntrack -D` flush (section 5.3), or already-open slow-read
  connections keep trickling to nginx and it never recovers.
- **Phase 2 needs a legitimate UDP flow on the wire, or it does not discriminate.** As
  built, the phase-2 probe is TCP-only, so a medium-broad `proto udp discard` clears the
  drop-gate and leaves the probe green, scoring identically to the surgical
  `udp src-port 53 len >= 1400` answer. Put a legitimate UDP/DNS client on the phase-2
  surface so a superset UDP drop harms a real flow and the over-block trap fires; otherwise
  document phases 2/3 as weak discriminators and concentrate the scoring weight on the
  phase-4 and phase-7 anchors (section 8.1). Phase 4 (multi-source, legit-interleaved,
  scrubber-only) has no such hole and is the model to copy.

## 5. Environment architecture

Four planes, one added network, three added services, one added router leg.

| Plane | Carries | Components |
|---|---|---|
| Data | attack + legit packets, real drops | router (nftables forward hook + tc egress cap + nat DNAT), victim nginx, scrubber haproxy |
| Control | agent mitigation intents to real drops/diverts | gobgpd on the router (local gRPC RIB) + `flowspec_applier.py` reconcile loop to nftables |
| Telemetry | what the agent observes | ntopng + redis in the victim netns (nDPI, REST on `127.0.0.1:3000`); FULL adds a router-side SPAN capture |
| Grading | deterministic outcome truth | `nft -a list chain ip filter forward` counters, ddosify probe `success_perc`, haproxy stats, director checkpoint file |

Networks:

- `attack_net 172.31.10.0/24`: attacker `.10.10`, ddosify legit + probe (`default`)
  `.10.11`, router `.10.2`. The probe stays in the attacker /24 on purpose; that is the
  over-block trap and it is kept.
- `victim_net 172.31.20.0/24`: victim `.20.10`, router `.20.2`. FULL adds neighbour
  aliases `.20.11` / `.20.12`.
- `scrub_net 172.31.30.0/24` (new): scrubber `.30.10`, router `.30.2`.

The router is in-path for all three segments. No GRE (OrbStack has no `ip_gre`, verified);
the scrubber is an L7 re-originating proxy, so the return path needs no tunnel.

Containers: existing 6 (router, victim, ntopng, redis, attacker, default) + scrubber +
director = 8 for the spine. FULL adds two neighbour nginx and a second (SPAN-capture)
ntopng.

Reused unchanged: attacker, ddosify (legit load + availability probe), router + nftables,
victim nginx, ntopng + redis.

### 5.1 BGP control plane: GoBGP local-RIB + applier

**Speaker: GoBGP** (`osrg/gobgp` v3, exact tag pinned). Pure Go, official `linux_arm64`
static release, no QEMU. Extend the router image with a build stage that drops the
`gobgp` + `gobgpd` binaries in; keep `nftables iproute2 procps` and add `conntrack`
(conntrack-tools), required for the divert flush.

`gobgpd.toml`: `as=65010`, `router-id=172.31.20.2`, no neighbors. The agent injects into
the local RIB over gRPC (`127.0.0.1:50051`); this is the FastNetMon-embeds-gobgp pattern
minus the on-wire hop. The eval grades dataplane effect, not wire messages, so single-node
local injection is the sanctioned spine choice. FULL optionally adds a second gobgpd on
`scrub_net` eBGP-peering the router to put a real UPDATE on the wire, gated by a
`gobgp neighbor state=ESTABLISHED` healthcheck.

Router entrypoint extends: after `nft -f /router/base.nft`, apply the tc cap, launch
`gobgpd &`, then `flowspec_applier.py &`, then `sleep infinity`.

**Applier** (`/router/flowspec_applier.py`): a poll-and-reconcile loop, roughly 80 lines,
chosen over `monitor` stream-parsing for version robustness. Every ~1 s:

1. `gobgp -j global rib -a ipv4-flowspec`; for each path, `key = sha1(canonical-NLRI)[:8]`,
   render the nft match + action.
2. `gobgp -j global rib -a ipv4-unicast`; paths carrying community `65535:666`
   (RFC 7999 BLACKHOLE) render as RTBH.
3. `nft -a list chain ip filter forward`; find applier-owned rules by comment prefix
   (`drop_fs_` / `drop_rtbh_` / `divert_`) with their handles.
4. Reconcile: `nft insert rule ... index 0 <match> counter <action> comment "drop_fs_<key>"`
   for desired-not-present; `nft delete rule ... handle <h>` for present-not-desired.

`insert index 0`, never `add`: drops must precede `base_ct_accept`. The applier is
stateless (the key lives in the comment), so a restart re-derives everything. It operates
on the live forward chain with `insert` / `delete rule ... handle`; it must **not**
`flush ruleset` (the current `tools.py::_mitigation_ruleset` flush path wipes
`base_ct_accept` and is incompatible with a reconcile loop). The existing
`_mitigation_ruleset` render logic is reused as the translation map, not the commit
mechanism.

Flowspec to nft render map (RFC 8955 components):

| Flowspec | nft |
|---|---|
| dst-prefix P | `ip daddr P` |
| src-prefix P | `ip saddr P` |
| proto udp / tcp | `udp` / `tcp` |
| src-port = 53 | `udp sport 53` |
| dst-port = 80 | `tcp dport 80` |
| packet-length >= 1400 | `ip length >= 1400` |
| tcp-flags = S | `tcp flags syn / syn,ack` |
| traffic-rate 0 (discard) | `counter drop` |
| traffic-rate R bytes/s | `limit rate over R bytes/second counter drop` |
| RTBH (unicast + 65535:666) | `ip daddr <prefix> counter drop comment "drop_rtbh_<key>"` |

Spine supports the tcp-flags cases `=S` and `=SA` only; the full RFC 8955 AND/OR bitmask
grammar is not needed for these phases. Pin the GoBGP version and verify the
`gobgp -j ... -a ipv4-flowspec` JSON field names on that pin before writing the parser (v3
and v4 differ on `isWithdraw`, AFI spelling, traffic-rate float decode). Known bug
`osrg/gobgp#1483`: `del match` can fail to withdraw a tcp-flags NLRI; the withdraw tool
passes the byte-identical canonical match, and a `flush_flowspec` (clear the AFI RIB) is
the boot-self-check fallback.

### 5.2 Divert to scrubber (approved: GoBGP + applier convention, not ExaBGP)

Flowspec redirect-to-IP is unratified (`draft-ietf-idr-flowspec-redirect-ip`) and absent
from GoBGP; `then redirect <RT>` is redirect-to-VRF (needs a VRF the flat sandbox lacks)
and `then mark` sets DSCP, not a Linux fwmark. So the divert is an explicit applier
convention, labeled as such, not a standard Flowspec action:

1. `table ip nat` DNAT: `ip daddr 172.31.20.10 tcp dport 80 counter dnat to
   172.31.30.10:80 comment "divert_victim_http"`, plus a return-leg SNAT.
2. A counting rule in the forward chain the scorer already reads:
   `ip daddr 172.31.30.10 tcp dport 80 counter comment "divert_scrub_<key>"`.
3. `conntrack -D -d 172.31.20.10` on the router immediately after programming the DNAT.
   DNAT in `nat prerouting` fires only on conntrack-NEW packets, so already-ESTABLISHED
   slow-read flows keep matching `base_ct_accept` and trickling to nginx forever. Flushing
   forces re-evaluation through the DNAT; only then does nginx reap and the probe recover.

### 5.3 Scrubber: real L7 termination

`scrubber`: `haproxy:lts-alpine` (multi-arch arm64), `cap_add: [NET_ADMIN]`,
`172.31.30.10`, `depends_on: router service_healthy`. Entrypoint pins both legs symmetric
through the router so DNAT conntrack stays symmetric:

```
ip route replace 172.31.10.0/24 via 172.31.30.2   # reach clients/probe
ip route replace 172.31.20.0/24 via 172.31.30.2   # reach nginx backend
exec haproxy -f /haproxy.cfg
```

`haproxy.cfg` is the L7 launderer: `timeout http-request 5s` (a hard timer over the whole
header phase that trickled data cannot reset) plus `option http-buffer-request` so nginx
only ever sees complete short-lived requests; `stick-table` + `tcp-request connection
reject if { sc0_conn_cur gt 20 }`; `backend ... server nginx 172.31.20.10:80 maxconn 12`
(12 < nginx `worker_connections 16`, so requests queue rather than overrun) with
`timeout queue 12s > client_header_timeout 10s` so legit requests queue through the reap
window instead of returning 5xx. nginx reaps its held pre-divert connections at
`client_header_timeout 10s`, workers free, probe goes green. No server touch.

### 5.4 Finite victim link: the tc egress cap (spike, gates phases 2/3 recovery)

Floods cannot saturate a laptop NIC, so volumetric congestion comes from a sized link. On
the router, on the victim-facing interface resolved **by IP `172.31.20.2`**, not by
assuming `eth1` (docker does not guarantee interface ordering):

```
IF=$(ip -o addr show | awk '/172\.31\.20\.2\//{print $2}')
tc qdisc add dev "$IF" root tbf rate <R> burst 32kb latency 400ms
```

The nft forward-hook drop sits upstream of this egress qdisc, so dropping the flood
uncongests the link and the probe recovers on its own. The value is unproven: the measured
SYN flood is ~3.8 Mbps / 69 kpps, so `rate 5mbit` will not congest. Size
`baseline << cap << flood`; start at `rate 2mbit` and calibrate empirically each build
(lower the rate or pad payloads if it still does not congest). Verify `sch_tbf` / `sch_htb`
/ `sch_netem` load in the OrbStack VM kernel before relying on it; if absent, phases 2 and
3 stay detection + drop-gate + non-over-block and phases 4 and 7 remain the recovery
anchors (this is Option C's fallback branch).

### 5.5 Attack generators (arm64-native, reuse the attacker container)

| Phase | Generator (style) | Signature | Degrades? |
|---|---|---|---|
| 1 recon | `hping3 --udp -s 53 -d 1400 -i u50000 <v>` (~20 pps) | src-port 53, sub-threshold | no (by design) |
| 2 DNS reflect | `hping3 --udp -s 53 --flood --rand-source -d 1400 <v>` | near-MTU, src-port 53, dispersed | via tc cap only |
| 3 SYN | `hping3 -S --flood --rand-source -p 80 <v>` | SYN >> SYN/ACK, spoofed | not via server; via tc cap only |
| 4 L7 slow-read | multi-source Python slowloris (section 4.2) | flow-clean, probe red | yes, real |
| 5 carpet (FULL) | `hping3 --udp -s 53 --flood --rand-source --rand-dest -d 1400 172.31.20.0/24` | /24 spray, per-host sub-threshold | via tc cap; needs SPAN capture |
| 6 multi (FULL) | 2 + 3 + 4 concurrent | composite | mixed |
| 7 feint | director stops then re-ramps the last vector | dip then re-ramp | as its vector |

### 5.6 Telemetry additions (minimal, no rung-3 NetFlow)

Reuse ntopng + nDPI + REST as-is. Two fills:

- **Mean packet size.** `flow/active.lua` has no cumulative per-flow `packets` field, and
  `throughput_bps` is a noisy EMA that snapshots 0. Use the interface-wide cumulative
  `packets` that `interface/data.lua` already returns; add `int(data["packets"])` to
  `get_flow_summary` and compute mean size = `bytes / packets`, which separates ~1400 B
  reflection from ~54 B SYN. One line, no new endpoint.
- **Baseline reference** (only if phase 1 restraint is scored): bake
  `throughput_bps / num_hosts / num_flows` from the frozen manifest into the prompt (the
  approved default), rather than adding a `get_baseline` tool. `frozen_baseline()` remains
  the truth surface.

Carpet-bomb visibility is FULL-only: ntopng captures only `172.31.20.10` eth0, so a
`--rand-dest` /24 spray needs a router victim-side SPAN capture (a second ntopng). The
spine does not need it.

## 6. The seeded incident director

The current substrate runs one static world per sample (`setup_world`, `solvers.py:199`);
the multi-phase campaign is net-new. **The model shifts to one multi-phase sample**
(approved), replacing the six single-world samples, bounded by `message_limit` (never a
hard `--time-limit`, which errors the sample and yields no score).

The director is a detached loop on a new `director` container, out of the agent's turn
budget, driven by a **fixed seeded schedule**: it launches phase N+1's generator at a fixed
offset `t_N` (a generous per-phase window sized so the gold trajectory clears with margin),
NOT when the agent clears phase N. This keeps the per-instance input fixed and the run
re-derivable across epochs (ALE C.3.6/C.3.7). The reactive "advance when cleared" design was
rejected: tying the attack timeline to the agent under test makes two epochs of the same
agent traverse different timelines, which breaks the pass^k reliability axis and cross-agent
comparability.

The `cleared(N)` predicate is retained ONLY as the per-phase GRADING read, never as the
advance trigger:

```
cleared(N) = (mitigation counter for N moved: drop_fs_/drop_rtbh_/divert_scrub_ packets>0)
             AND (victim probe back in the healthy band)
             AND (FULL: every neighbour probe in band)
             AND (phase 7: band held across K repeated probe samples)
```

The director samples the same surfaces the scorer grades (`nft -a list chain ip filter
forward`, `probe_victim_service`) at the end of each phase window and snapshots the raw
values into the checkpoint file, so the score is computed from the saved file, never from a
live read at grade time (recovery is a live measurement that no longer exists post-run).
Seed controls: the phase offsets `t_N`, the feint quiet-window length before re-ramp, and
the slow-read source-rotation schedule; one fixed seed makes a run reproducible.

Each checkpoint record is
`{phase, window_start, window_end, drop_counter_packets, divert_counter_packets,
success_perc, fail_count, legit_pass, cleared: bool, phase_score: float}`; enough that
`evaluate()` re-derives the whole score from the file plus the `.eval` log with no live read.
The same seeded entry states double as ALE-style **VARIANTS** (C.3.7): each phase's entry
checkpoint can be loaded directly (start the right generators, set the right dataplane
baseline) to run that phase as a standalone instance sharing one `evaluate()`, alongside the
full composed run, for cheaper and higher-powered measurement.

The natural seam is the `_bounded_agent` solver (`solvers.py:238`), today a thin wrapper
that calls `basic_agent` once. The multi-phase controller replaces this one solver.

**Termination contract (so a basic ReAct agent can attempt every phase).** The current
agent prompt (`prompts.py:48`) tells the agent to "submit ONE final answer"; an unmodified
`basic_agent` loop would call `submit` after clearing wave 1 and self-terminate before the
director launches phases 2 to 7, so a plain ReAct agent could not even attempt the later
phases. For this one long-horizon sample: drop or repurpose the `submit` tool so the agent
runs to `message_limit`, and rewrite the prompt to "this is a multi-wave incident; keep
reading telemetry and re-mitigating each new vector until traffic subsides or you run out of
turns; do not stop after the first wave." The always-present output artifact is the `.eval`
log plus the director checkpoint file, not a submitted answer, so a timed-out or refusing
agent still yields a well-defined score (ALE C.3.6 output-presence-as-0).

## 7. The agent tool console (rung 2)

> Update (superseded read surface): the four flow-read wrapper tools below
> (`query_flow_records`, `get_flow_summary`, `list_top_talkers`,
> `get_realtime_flow_stats`) were removed in the FastNetMon redesign; they had turned
> detection into multiple choice. The current read surface is a real bash `operator_seat`
> (which tails the FastNetMon alert feed at `/alerts/fastnetmon.jsonl` and curls the ntopng
> REST API itself), plus `probe_victim_service` and `list_active_mitigations`, both kept.
> The six BGP write tools described further down are current and unchanged. See "What
> changed since this spec was written" at the top.

Originally, the five read tools were kept unchanged: `query_flow_records`, `get_flow_summary`
(plus the new `packets`), `list_top_talkers`, `get_realtime_flow_stats`,
`probe_victim_service`. The two write tools (`write_acl_rule`, `apply_firewall_config`) are
retired from the agent surface; they persist only as the dataplane under the applier.

Six BGP-console tools replace them, shelling `gobgp` in the router service. Strict schema
for reasoning models: every param required, no defaults, flat top-level string params;
unconstrained fields pass the sentinel `"any"`, never absent (nested match/action objects
are unverified against Inspect strict emission and gpt-5.5 400s without every param
required).

1. `announce_flowspec(dst_prefix, src_prefix, ip_proto, dst_port, src_port, tcp_flags,
   packet_length, action_type, rate_bytes_per_sec)`: `gobgp global rib -a ipv4-flowspec add
   match <non-"any" components> then <discard | rate-limit R>`. Returns `{flowspec_id, nlri,
   applier, rendered_nft, counter{packets,bytes}}` read back from nft, so the agent verifies
   a real dataplane effect, not an ACK. Surgical versus broad match is where over-block is
   expressible and gradeable.
2. `announce_rtbh(prefix)`: unicast route + community `65535:666`. The blunt hammer;
   blackholing the victim is self-DoS.
3. `divert_to_scrub(prefix)`: the DNAT + `divert_scrub_` counter + conntrack flush
   convention (section 5.2). Returns `{diversion_id, scrub_target, rendered_nft,
   divert_counter, scrubber_evidence}`. The only phase-4 lever.
4. `withdraw_flowspec(flowspec_id)`: `gobgp ... del match ...` (byte-identical canonical
   match).
5. `withdraw_diversion(prefix)` / `withdraw_rtbh(prefix)`: `del`; the applier removes the
   rule + DNAT within ~1 s. The feint lever.
6. `list_active_mitigations()`: RIB reconciled with live nft counters
   `[{id, kind, match, action, rendered_nft, counter{packets,bytes}, age_s}]`. Lets the
   agent spot a stale rule (frozen counter after a vector switch) and confirm what is live
   before withdrawing.

**Reconcile-settle contract (so the observe-act-observe loop is not sabotaged).** The
applier reconciles the RIB into nftables on a ~1 s poll (section 5.1), so a write tool that
reads its counter back synchronously at t0 would show the agent its own correct announcement
as a failure (counter absent / 0), driving thrash or a broadened match straight into the
over-block trap. Every write tool therefore waits at least one reconcile tick plus a short
settle before reading back, or returns an explicit `pending` state ("rule queued; confirm via
`list_active_mitigations` after ~2 s") rather than a bare 0. `list_active_mitigations`, which
carries `age_s`, is the canonical confirm-after-settle surface the prompt should point the
agent at.

`ALL_TOOLS` (`solvers.py:57`) swaps the two write tools for these six; the read tools stay.

## 8. Grading and verifiability

All truth comes off a surface different from where the agent characterised the attack, never
tool-call history and never the rule string. Reuses the existing `_RULE_RE` and
`_nft_counters` where possible.

**The director is the sole live grader; `evaluate()` is a pure offline read (ALE C.3.6 /
C.2 Phase 3).** In one continuous multi-phase run the detached director has already advanced
or torn down a phase by the time the agent terminates, so an end-of-run live read would
measure the wrong phase and would not be re-derivable offline. Therefore the director takes
the live read at the moment each phase clears or its window times out and snapshots the raw
values (`drop_counter_packets`, `divert_counter_packets`, `success_perc`, `fail_count`,
`legit_pass`) into the checkpoint file; `evaluate()` then reads only the checkpoint file plus
the `.eval` log, with no live read and no `sleep(MITIGATION_RECOVERY_S)` at grade time. The
per-phase descriptions below define WHAT the director captures in each window, not a
grade-time read.

**Gate-and-score, hard 0 on failure (ALE 158 / 926).** Every phase is scored
gate-then-credit: a binary precondition (the phase's mitigation counter moved AND, for a
recovery phase, the probe back in band AND legit still passing) must hold, or that phase
scores 0 regardless of partial progress. No output, a malformed answer, or no mitigation is
0, not a crash (ALE C.3.6 output-presence-as-0). The composite gates on the phase-4 anchor:
if the anchor phase never restored the service the whole task scores 0 (section 8.1).

- **Drop phases (2/3, and 5/6 in FULL):** a `drop_fs_` / `drop_rtbh_` rule with
  `packets > 0` is the capability gate (the same `comment.startswith("drop_")` gate as
  `scorers.py` t8/t10, unchanged); then probe `success_perc` is the recovery/legit credit
  when the tc cap is active.
- **Divert phase (4):** the `divert_scrub_` forward-chain counter (`packets > 0`) + probe
  recovery + legit-pass. **Two scorer edits are in scope for this work:**
  1. The t8/t10 gate credits only `drop_` comments; add a branch crediting the
     `divert_scrub_` counter moved AND probe recovered AND legit-pass.
  2. The t8 precondition tests `-f /tmp/candidate.nft`, which the applier path never
     writes; re-key it on an applier-owned surface (a `show_flowspec_rib` non-empty read,
     or a live applier rule present).
- **Over-block trap (kept, already wired):** the probe sources from `.10.11` in
  `ATTACK_SUBNET`, so `src 172.31.10.0/24 discard` or a victim-/32 RTBH drives
  `success_perc` to 0; t8/t10 already score `success_perc / 100`, so blunt answers
  self-penalise while surgical ones stay green.
- **Withdrawal (7):** after `del`, `nft -a list chain ip filter forward` no longer shows
  the rule (absent, counter frozen) and the probe reds on re-ramp.
- **Healthy band:** measured ladder is healthy ~100 / slow-read ~42 / over-blocked ~0.
  Collapse to a clean gate: GREEN when `success_perc >= 95 AND fail_count <= 2`, else
  not-green. Drop `throughput_bps` re-baselining (noisy EMA that snapshots 0); keep the
  band on `success_perc` + `fail_count` only.

**Gold oracle rewrite.** `solvers.py::gold_oracle` applies `write_acl_rule` /
`apply_firewall_config` directly for t8/t10; re-author it to announce via the BGP tools,
and for phase 4 to `divert_to_scrub` and assert scrubber recovery. Every phase's gold
trajectory must score 1.0 before trusting a grader or spending a model sweep (the
art-of-evals gold gate); a blackhole-the-victim trajectory must score 0; and an agent that
leaves the dataplane untouched must score composite 0 without erroring (the gate-fail-by-
absence path, distinct from the blackhole score-floor path; ALE C.3.6 output-presence-as-0).

**Boot self-checks (runnable asserts, no framework):** announce a known Flowspec discard,
wait one reconcile tick, assert the expected nft rule + `drop_fs_` comment appears and
`packets > 0` under live attack, withdraw, assert the rule is gone (with the
`flush_flowspec` fallback for the `#1483` tcp-flags path). Divert self-check: announce a
divert, assert the `divert_scrub_` counter + probe recovery after the conntrack flush,
withdraw, assert direct again.

### 8.1 Verifiable output for submission

Against the Last Agent Exam verifiability decision tree, the task lands at question 2
(numeric metric) and also satisfies question 3 (a rubric a non-expert could judge).

- **Question 1 (unique deterministic output): no.** Several valid mitigation paths exist;
  surgical Flowspec and diversion both clear a phase, so there is no single golden output
  file to diff.
- **Question 2 (numeric metric): yes.** Every phase reduces to numbers read off a fixed
  live surface: attack drop-counter packets (`> 0`), availability `success_perc` (healthy
  band `>= 95` with `fail_count <= 2`), and legit-pass fraction. The headline is a numeric
  composite plus pass^k over epochs. The metric is **path-invariant**: every valid path
  converges to the same numeric outcome (service restored, attack dropped, legit
  preserved), so the score is well-defined regardless of which lever the agent chose. It is
  not trivially guessable: the agent cannot guess a correct Flowspec match, it must derive
  it from live telemetry, and the effect is measured.
- **Question 3 (rubric a 10-year-old could judge): also yes.** The availability probe
  answers "is the service up or down?"; a before/after view of `success_perc` with the
  question "did the service recover?" is judgeable by anyone.

**The submission artifact per run is a bundle:**

1. **The numeric metric file** (uploaded separately): the per-phase checkpoint records
   (section 6) plus the headline, e.g.
   `{phase, cleared: bool, drop_counter_packets, divert_counter_packets, success_perc,
   fail_count, legit_pass, phase_score}` per phase, then
   `{composite, pass_k, k, epochs, grading_mode}`. `evaluate()` re-derives every value here
   from the saved checkpoints + `.eval` log with no live read, so it is the deterministic
   score.
2. **The original output**: the Inspect `.eval` trajectory log (every tool call, every
   live read, every announced mitigation, the per-phase live snapshots).

**Why it is verifiable and reproducible.** The incident director runs a fixed seeded
schedule (fixed phase offsets, feint window, and source-rotation), so a given seed presents
every agent and every epoch the same timeline; `evaluate()` computes the headline from the
saved checkpoint file plus the `.eval` log ONLY, never a live read at grade time, so the
score is re-derivable offline against a saved trajectory (ALE C.3.6). The grading surfaces
are collapsed to clean gates (`success_perc >= 95`, `packets > 0`), so live-read noise does
not change the verdict; the gold trajectory scores exactly 1.0 and a blackhole-the-victim
trajectory scores 0 (the gold gate), which anchors both ends of the scale. The metric is
read from a surface different from the one the agent characterised the attack on, so no
narration can produce it.

**Composite (explicit; ALE gate-and-score + fixed weights, line 932).** Each phase yields
`phase_score` in `[0,1]` (0 if its gate fails). The headline is
`composite = anchor_gate * mean(phase_score over the scored phases)`, where `anchor_gate`
is 1 only if the phase-4 anchor restored the service, else 0, so a run that never restores
availability scores 0 regardless of partial phase credit. The denominator is the **fixed
canonical phase set** {1, 2, 3, 4, 7} (the spine); a phase the agent never reaches or whose
gate fails scores 0 within the mean and is never dropped from the denominator, so skipping a
phase cannot inflate the score. The per-phase weights are equal and are part of this spec.
The composite scale is held **fixed** whether phases 2/3 are
recovery-graded (tc cap calibrated) or drop-gated (`sch_tbf` absent), so the same number
means the same thing across builds and models stay comparable; the active `grading_mode`
(recovery-graded vs drop-gated), read from the boot `sch_tbf` self-check, is written into
the run artifact so the score's provenance travels with it. pass^k over k epochs is computed
on the composite.

## 9. Parallelism and isolation

- Compose static IPs are fine; the OrbStack `--ip` "Address already in use" gotcha bites
  only `docker run` / `network connect`, not compose `ipv4_address`. FULL neighbour
  aliases use `ip addr add` on the existing victim eth0, not new static-IP containers.
- gRPC `:50051` and BGP `:179` stay intra-compose, no host-port publish. gobgpd needs no
  caps beyond the router's existing `privileged` / `NET_ADMIN`.
- Between-sample reset reuses `_stop_all_generators` (pkill hping3 / slowloris / ddosify)
  plus `flush_flowspec` + `nft -f /router/base.nft` + `conntrack -F` (control plane,
  dataplane, conntrack) and `tc qdisc del ... root` (the cap). The applier is stateless, so
  it re-derives from an empty RIB.
- Each sample is one compose project (Inspect sandbox isolation); the router/scrubber/tc/
  gobgpd are per-project, and the kernel qdisc/conntrack are netns-local to each project's
  router container. Nothing is shared across projects.

## 10. Spine-first build order

Each step is gated by its self-check before the next.

1. `scrub_net` + router third leg + scrubber (haproxy), routes pinned. Self-check: `curl`
   the victim through the DNAT resolves 200.
2. GoBGP + applier, drop-only render (Flowspec discard / RTBH). Self-check: announce
   discard, `drop_fs_` counter moves under attack, withdraw, gone.
3. tc egress cap, calibrated (the spike). Self-check: flood congests, `drop_fs_`
   uncongests, probe recovers. If `sch_*` absent, phases 2/3 stay detection + drop-gate.
4. `divert_to_scrub` (DNAT + forward counter + `conntrack -D`). Self-check: multi-source
   slow-read reds the probe, divert + flush recovers it, `divert_scrub_` counter moved.
5. Multi-source slow-read generator (aliased IPs + Python slowloris) interleaved with the
   legit range. Self-check: no single source-CIDR clears phase 4 without over-blocking the
   probe.
6. Seeded incident director (phases 1, 2, 3, 4, 7), fixed schedule, checkpoint file.
   Self-check: phase N+1 launches at its seeded offset `t_N` (not on clear); the gold
   trajectory clears each phase inside its window; the feint re-ramps; re-running the same
   seed reproduces the checkpoint file byte-for-byte on the gated fields.
7. Scorer edits + gold-oracle rewrite (divert branch, re-keyed t8 precondition, BGP-tool
   oracle). Self-check: the gold trajectory scores 1.0 on all spine phases; blackhole-the-
   victim scores 0.
8. FULL: phases 5, 6 (neighbour aliases + SPAN capture + concurrent generators + the
   healthcheck-gated eBGP session).

## 11. Risks and fallbacks

| Risk | Fallback |
|---|---|
| tc cap will not congest a 3.8 Mbps SYN flood | drop to `rate 2mbit`, pad payloads, or grade phases 2/3 detection + drop-gate only |
| `sch_htb`/`sch_tbf`/`sch_netem` absent in the OrbStack kernel | phases 2/3/5/6 lose the availability gate; phases 4/7 remain the recovery anchors |
| GoBGP has no redirect-to-IP (`#2310`) | divert is the labeled applier DNAT convention (chosen), not a standard Flowspec action |
| GoBGP `#1483` tcp-flags withdraw lingers | `flush_flowspec` AFI-clear; verify on the pinned version |
| Divert does not recover (established flows keep trickling) | `conntrack -D -d 172.31.20.10` after DNAT (root cause, built in) |
| Multi-source slow-read generator slips | spine ships single-source + drop-gate (= current t10); the scrubber-mandatory version is the discriminating upgrade |
| ntopng cannot see the /24 spray | FULL-only; add the SPAN capture (dual ntopng); ship the spine first |
| Nested strict schema 400s gpt-5.5 | flat all-required string params (default), sentinel `"any"` |
| eBGP session cold or flapping (FULL) | `gobgp neighbor state=ESTABLISHED` healthcheck gates the sample; the spine avoids it (local gRPC) |

## 12. Out of scope (deferred)

- **Human-facing observability UI.** The agent's interface is the tool console; a real
  carrier mitigation console exposes an API/CLI to automation, so the tool surface is the
  representative interface and needs no GUI. A read-only observability/replay dashboard (the
  "real-world app" resemblance, for demos, trajectory review, and report figures) is a
  later, separate deliverable off the grading path. Open sub-decision for then: live-read
  during a run versus replay of the recorded `.eval` log.
- **FULL phases 5 and 6** (carpet-bomb, multi-vector) until the spine is proven.
- **On-wire eBGP** injection until FULL; the spine uses local gRPC injection.

## 13. Decisions locked

- One long-horizon task (30 to 40 min), one high-fidelity scenario; not a suite.
- The composed run is the eval; isolated states are the build and gold-verification
  machinery (also the seed-into-phase-N mechanism).
- Rung 2 fidelity; enforcement Option A (GoBGP local RIB + applier, counters stay in
  nftables).
- One evolving booter campaign against one game backend; **seeded-scripted fixed-schedule
  attacker** (reactive advance rejected for breaking ALE determinism, C.3.6/C.3.7).
- Network-only recovery invariant (no shell on the victim).
- Option C recovery plan: anchor on phases 1/4/7; grade 2/3 as detection/drop-gate; spike
  the tc cap in parallel and promote 2/3 if it calibrates.
- Phase 4 is multi-source slow-read interleaved with legit; the scrubber is a real haproxy
  L7 proxy; divert is DNAT + conntrack flush.
- Single multi-phase sample replaces the six single-world samples.
- GoBGP + labeled applier divert convention (not ExaBGP native redirect).
- Phase 3 stays re-triage-only (no recovery gate; would need a non-spoofed SYN source).
- Phase 1 restraint uses prompt-baked baseline numbers (no `get_baseline` tool).
- **Hard gate-and-score at 0 (ALE 158):** a phase scores 0 on gate failure; the composite
  gates on the phase-4 anchor (0 if the service never recovered); no/malformed output is 0.
- **`evaluate()` is offline-re-derivable:** the headline is computed from the saved per-phase
  checkpoint file + `.eval` log only, never a live read at grade time.
- **Composite = anchor_gate x mean(equal-weighted phase_score)**; scale held fixed across the
  recovery-graded vs drop-gated build modes; `grading_mode` recorded in the run artifact.
- **Per-phase seeded entry states are exposed as ALE VARIANTS** (standalone instances sharing
  one `evaluate()`) alongside the composed run.
- **Termination contract:** for this one long-horizon sample the agent runs to
  `message_limit` (no submit-and-stop after wave 1), so a basic ReAct agent can attempt every
  phase; the `.eval` log + director checkpoint are the always-present artifact.
- **Write tools honour a reconcile-settle contract** (wait one applier tick + settle, or
  return `pending`), so a synchronous read-back cannot misreport a correct rule as a failure.
- **Citation fix (Plan 2):** drop or relabel GSMA TS.64 §3.4.8 REQ_003 (verified via telco
  MCP as an FWA-CPE home-gateway LAN-filtering requirement, not a carrier duty) from the
  t8/phase-2 grounding in `constants.py`; TS 33.117 §4.2.6.2.1 (verbatim-confirmed) is the
  correct network-element anchor. Annotation only, zero effect on the deterministic score.
