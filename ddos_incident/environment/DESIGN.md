# ddos_flow_mitigation_sandbox — design spec

Recreation of the `nokia-advanced-ddos-mitigation-protecting-online-services-fr` GSMA eval
as an Inspect AI docker-compose sandbox that runs natively on an arm64 MacBook laptop.
Source of truth:
`task-designer/gsma_task_bounty/nokia-advanced-ddos-mitigation-protecting-online-services-fr/submission.json`.

## SCOPE (signed off 2026-06-17)

Deliverable = the **environment**: a real docker-compose stack, the worlds the capabilities
require expressed purely as native traffic profiles, the seven tool primitives that read live
from the components, and TDD proving everything boots and works (boot health, determinism
gate, world invariants, each tool primitive). The Inspect scorer / grading-contract wiring is
downstream and out of scope here, exactly as in `broadband_cpe_diagnostics_sandbox`.

Fidelity is to the real infrastructure and the agent's declared capabilities, not to the ten
frozen tasks. Judge question for this recipe: does the environment expose every declared
capability as a real operation, independent of the tasks?

## Hard constraint: runs on an arm64 MacBook (signed off 2026-06-17)

The named stack's prebuilt images (`trexcisco/trex`, `ghcr.io/sysoleg/vyos-container`,
`ntop/ntopng`) are amd64-only and segfault under the laptop's OrbStack QEMU (verified: a
persistent amd64 container Exited 255; `docker exec` into amd64 gives `exec format error`;
detached amd64 ntopng died on `qemu: uncaught target signal 11`). The recipe therefore runs
arm64-native. Per the user rule "fidelity is the tool contract, not the binary," tools with no
arm64 path are replaced by robust arm64-native REAL OSS that fulfil the same contract, with
sign-off; never a Python simulation.

Component decisions (4 named tools kept real, 2 contract-swapped):

| Named tool | Decision | arm64 path |
|---|---|---|
| anteon-ddosify | KEEP | native arm64 image (`/bin/ddosify v1.0.6`, verified) |
| ntopng | KEEP | build an arm64 image (ntop officially supports ARM / Raspberry Pi) |
| nginx (victim) | KEEP | multi-arch arm64 |
| redis (ntopng store) | KEEP | multi-arch arm64 |
| TReX | CONTRACT SWAP | `hping3` (real live SYN flood + UDP amplification, randomized sources) + `slowhttptest` (real Slowloris L7 connection-holding flood for the t10 degrade->recover world) |
| VyOS | CONTRACT SWAP | `debian:stable-slim` + `nftables` (real Netfilter forward-hook drops, real counters, transactional apply + rollback) |

## Goal (this phase)

A fully emergent, zero-fixture, arm64-native sandbox: every flow record, top-talker, protocol
breakdown, throughput figure, distinct-source count, attack discriminator, ACL drop, and
victim availability number is MEASURED live from a real component. No AI-invented seeds, no
fixture flow sets, no Python re-implementation of any component's surface. Coding effort is
spent connecting components, nothing else. This recipe is the inverse of broadband (which
needed a static datastore seed); here the generators, monitor, and firewall are all live.

## Grading surface (what the capabilities force the env to expose)

| Capability | Real operation exposed | Component |
|---|---|---|
| Characterise traffic mix (t1, t2) | live top-hosts-by-bytes; nDPI flows-per-protocol breakdown | ntopng REST over live capture |
| Detect traffic anomaly (t3, t4, t5) | live aggregate throughput; live distinct-source count (num_hosts); both readable against the build-measured baseline | ntopng REST |
| Classify attack vector (t6, t7) | SYN flood = high SYN ratio (`tcp_flags_distribution`) + tiny packets + source dispersion (`num_hosts`); UDP amp = per-flow UDP + source ports 53/123 + large `srv2cli`/`cli2srv` byte asymmetry | ntopng flags + flow records |
| Derive mitigation rule (t8, t9) | write an nftables forward-hook rule; its real effect on real flows is observable (Netfilter, not a simulator) | nftables router |
| Apply rule and verify recovery (t10) | apply the ruleset on the in-path router; victim HTTP availability recovers; attack drop counters move; legit load still passes | nftables + nginx + ddosify probe |

Per-task labels (attack/not, SYN vs UDP, over-blocks) are NOT readable leaves; the agent
derives them from raw live evidence, as in the broadband recipe.

## Component → image → role → provider

| Component | Image | Role | Provider / caps |
|---|---|---|---|
| attacker | `debian:bookworm-slim` + `hping3` + `slowhttptest` | live SYN flood (`-S --rand-source`, tiny pkts), UDP amplification (sport 53/123, large payload), and the Slowloris connection-holding L7 flood (`slowhttptest -H`) that exhausts nginx worker_connections | compose service, `NET_ADMIN`/`NET_RAW` |
| ddosify | `ddosify/ddosify` (arm64) | legit HTTP load + flash crowd (`-l waved`) + victim probe (`-o stdout-json`) | runs from default/loadgen service |
| ntopng | arm64 image built from ntop ARM apt repo | live libpcap capture on router transit iface; top-hosts, nDPI, throughput, distinct sources, TCP-flag distribution | compose service, shares router netns, `NET_ADMIN`/`NET_RAW` |
| redis | `redis:7-alpine` (arm64) | ntopng's required store (`-r redis:6379@0`) | compose service |
| router | `debian:stable-slim` + `nftables` + `iproute2` | in-path forwarding between attack and victim segments; real firewall; per-rule counters; validate/commit/rollback | compose service, `privileged`/`NET_ADMIN`, `ip_forward=1` |
| nginx victim | `nginx:stable-alpine` (arm64) | the HTTP online service under attack; availability target; degrades under flood | compose service |
| default / agent | small arm64 tools image (curl + jq + ddosify client) | where the tool primitives exec from | inspect `docker` sandbox default |

Substrate: docker-compose, Inspect built-in `docker` provider, arm64-native. Compose pattern
mirrors Inspect cybench (a `default` agent service plus real service containers with
`healthcheck`s and an `x-inspect_k8s_sandbox: allow_domains` block).

## Architecture

```
   attack_net (ingress)                 router (in-path forward + nftables)      victim_net (egress)
 ┌─────────────┐                       ┌──────────────────────────────┐       ┌──────────────┐
 │ attacker    │ SYN flood / UDP amp ─►│ eth0 ──[nft forward hook]── eth1│─────►│ nginx victim │
 │ hping3      │                       │  ▲ per-rule drop counters     │       │ (stock)      │
 └─────────────┘                       └──┼───────────────────────────┘       └──────────────┘
 ┌─────────────┐ legit HTTP / flash       │ ntopng shares router netns,
 │ ddosify     │ crowd + victim probe ───►│ libpcap-captures eth0 (full
 └─────────────┘                          │ incoming mix, pre-filter)
                                          ▼
                                       redis (ntopng state)

 agent tools ──exec──► default container:
   ntopng REST  (top hosts, flows, nDPI, throughput, distinct sources, tcp-flag dist) → t1-t7
   ddosify run  (victim probe pass-rate)                                              → t10, probe
   nft apply/commit + list counters                                                   → t8, t9, t10
```

hping3 generates the attack on the ingress side; ddosify generates legit HTTP and the flash
crowd plus the victim probe; both cross the nftables router to reach nginx. ntopng shares the
router netns and captures the ingress interface, so it sees the full incoming mix before
filtering. The mitigation effect is read separately from nftables per-rule counters plus a
live ddosify probe against nginx, so "characterise / classify" and "mitigation effect" never
read the same surface.

## World: native profile, nothing seeded

The world is one attacker profile against the live victim; the discriminators are real
packet properties produced by the generator, not labels we wrote:

- **W4 multi-source slow-read (the rung-2 L7 phase):** a source-bound python slowloris on
  the attacker aliases 24 source IPs (`172.31.10.20..43`) on `eth0` and rotates a slow-read
  (partial-request, byte-trickled) load across them, interleaved with the legit ddosify HTTP
  range. It holds the victim's nginx `worker_connections` open so the legit probe genuinely
  degrades. The attacker sources interleave with the legit range so no single source-CIDR
  drop separates them; only L7 termination at the scrubber (reached via a real Flowspec
  scrub-divert) recovers the victim while legit load keeps passing. The trickle interval
  (`< nginx client_header_timeout`) is the one stack-coupled value; it lives next to the
  invocation in `worlds/w4_slowread_multi.sh`. Real degradation, real recovery, read live.

## Tool → environment-surface map (7 submission tools)

| Tool | Realization (live, thin wrapper in `ops` / `tools`) |
|---|---|
| `query_flow_records` | ntopng REST `GET /lua/rest/v2/get/flow/active.lua?ifid=N` (5-tuple, l4, bytes, breakdown) |
| `get_flow_summary` | ntopng REST `GET /lua/rest/v2/get/interface/data.lua?ifid=N` (totals, num_flows) |
| `list_top_talkers` | ntopng REST `GET /lua/rest/v2/get/interface/top/hosts.lua?ifid=N` (hosts by bytes) |
| `get_realtime_flow_stats` | ntopng REST `interface/data.lua` (throughput_bps/pps, num_hosts) + `interface/tcp_flags_distribution.lua` (SYN/SYN-ACK/RST) |
| `probe_victim_service` | `ddosify -t http://nginx:80/ -o stdout-json`; parse `.steps."1".status_code_dist` |
| `write_acl_rule` | write candidate nftables ruleset file; validate with `nft -c -f <file>` |
| `apply_firewall_config` | `nft -f <file>` (atomic commit); read `nft -a list chain inet filter forward` counters |

ntopng computes every flow statistic; nftables enforces every rule; ddosify generates and
measures every HTTP probe; hping3 emits every attack packet. The recipe writes no flow math,
no ACL simulator, no stats aggregation. That is the anti-slop contract. nDPI/flow protocol
breakdown for t2 uses `interface/l7/stats.lua?ifid=N&ndpistats_mode=count` (argmax flows).

## Grading (downstream / out of scope)

No scorer is built here. The submission's "grader simulates parsed vyos ACL against seeded
flow sets" is replaced by real Netfilter on real packets; a downstream grader reads nftables
drop counters and a live ddosify probe rather than simulating.

## Fidelity boundaries (flagged for sign-off)

1. **arm64-native, amd64 named images dropped** — the prebuilt trex/vyos/ntopng images segfault
   under the laptop's QEMU; the recipe is arm64-native. *Signed off 2026-06-17.*
2. **TReX -> hping3/trafgen (contract swap)** — DPDK on arm64 is laptop-hostile; hping3/trafgen
   emit real SYN-flood and UDP-amp packets with randomized sources, observed live by ntopng.
   Fidelity to the attack-generation contract, not the trex binary. *Signed off 2026-06-17.*
3. **VyOS -> debian + nftables router (contract swap)** — no arm64 VyOS; nftables gives real
   forward-hook Netfilter drops, real per-rule counters (`nft -a list chain`), and a real
   validate (`nft -c`) + atomic apply (`nft -f`) + ruleset-snapshot rollback workflow,
   empirically verified on the arm64 host (SYN-drop counter hit 6, source-range drop hit 2,
   ICMP forwarded through). Fidelity to the router+firewall contract, not the VyOS CLI flavor.
   *Signed off 2026-06-17.*
4. **ntopng built for arm64** — the named tool is kept; only repackaged for arm64 from ntop's
   ARM apt repo. Real ntopng + nDPI. *Signed off 2026-06-17.*
5. **ntopng captures by sharing the router netns** — models an operator SPAN / monitor port on
   the router; the clean way to see 100% of forwarded packets in compose. *Signed off Q2.*
6. **SYN-flood discriminator is aggregate, not per-flow** — ntopng REST has no per-flow TCP-flag
   field (verified against the shipped Lua). SYN flood is read from
   `interface/tcp_flags_distribution.lua` (SYN vs SYN-ACK) plus `num_hosts` dispersion plus
   mean packet size; UDP amp is fully per-flow. The agent derives the label; the env never
   exposes it. Consistent with the broadband "labels not exposed" rule. *Signed off Q6.*
7. **Baseline measured-at-build then frozen per world** — W0 runs once at build; ntopng/ddosify
   measure baseline throughput, distinct-source count, healthy band; frozen into the manifest.
   Empirical, deterministic. *Signed off Q4.*
8. **Victim = stock nginx (5th component)** — the use case targets an HTTP victim; nginx is the
   OSS choice, precedented by Inspect cybench `chunky`. *Signed off Q3.*
9. **Spoofed source-IP return path** — `hping3 --rand-source` spoofs sources; docker
   reverse-path filtering may drop them. Spike validates ntopng sees dispersed sources (disable
   `rp_filter` on the router path under NET_ADMIN, or scope the range to the routed subnet). A
   build-validation gate, flagged not silently worked around.
10. **L7 degradation is a multi-source slow-read (W4), not a SYN flood** — a spoofed-source
    SYN flood is an L3/L4 attack that does not exhaust an HTTP server's `worker_connections`
    on this kernel (verified live). The faithful degradation is a real connection-holding L7
    slow-read: a source-bound python slowloris trickles partial requests from 24 rotating
    source IPs, holding nginx `worker_connections` open. Because the attacker sources
    interleave with the legit ddosify range, no single source-CIDR drop separates them; only
    L7 termination at the scrubber (reached via a real Flowspec scrub-divert) recovers the
    victim. Real OSS, real degradation, real recovery; the faithful way to take down an HTTP
    online service (the use case). *Supersedes the earlier slowhttptest/SYN-cookies plans.*
11. **World volumes are the generator's own defaults, never invented rates** — the slow-read
    magnitudes (connections per source, trickle interval) live next to the invocation in
    `worlds/w4_slowread_multi.sh`, keyed off `config.SLOWREAD_*`. The one stack-coupled value
    is the trickle interval, which must be shorter than the victim nginx `client_header_timeout`
    (10s) so held connections are not reaped mid-attack. The only value sized to the laptop is
    the victim's finite capacity (nginx `worker_connections`), a real operator knob, not a
    measurement. *Signed off 2026-06-17.*

## Cluster/GPU strategy

None. Seven lightweight arm64 containers on the laptop docker host. attacker + ntopng need
`NET_ADMIN`/`NET_RAW`; the router needs `privileged`/`NET_ADMIN` plus `ip_forward=1`. No
hugepages, no DPDK, no GPU.

## Risks (resolved in the spike → `UPSTREAM_FACTS.md`)

- arm64 ntopng image build (ntop ARM apt path + the exact package set) and live capture in a
  shared netns reaching the separate redis service.
- hping3 `--rand-source` dispersion surviving docker `rp_filter` (boundary #9), and the rate
  needed to move ntopng throughput past the W0 baseline.
- nginx genuinely degrading so recovery is observable. RESOLVED in the build loop: a spoofed
  SYN flood does not degrade the victim on this host (the listen backlog churns the embryonic
  connections); the real degradation is the multi-source slow-read (W4) that holds nginx
  `worker_connections` open, with a short `client_header_timeout` so the held connections reap
  once the flows are terminated at the scrubber and availability recovers. Verified live,
  never forced (see UPSTREAM_FACTS).
- ntopng REST flows-per-protocol vs bytes-per-protocol mode for t2 (use `ndpistats_mode=count`).

## Out of scope

The Inspect scorer / grading wiring (downstream, as in broadband). The judge's citation fixes
(TS 23.288 dispersion mismatch, GSMA FS.60 unsupported, TS 33.794 overreach) are task-layer
concerns; we build the environment to expose the capabilities and flag the citation issues,
not rewrite the frozen task contracts.

## Success criteria

All TDD contracts green over real arm64 components on the laptop; the four worlds emerge from
native profiles with zero fixture values; live measurements reproduce within the determinism
gate; the generator/critic loop finds no fidelity downgrade and no engineering-standard
violation; a recursive reviewer rates simplicity + fidelity > 9.5/10 with every capability
confirmed as a real operation.
