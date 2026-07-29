# ddos_flow_mitigation_sandbox

An arm64-native docker-compose environment that reproduces a DDoS detection and flow
mitigation lab for the **nokia-advanced-ddos-mitigation-protecting-online-services**
GSMA eval (see `DESIGN.md`). It is the environment substrate only; the Inspect eval is
wired separately. No component surface is re-implemented in Python; the eval's tools read
live from real containers (ntopng REST, nftables counters, ddosify JSON), and the
slow-read world emerges from a native multi-source traffic profile.

## Use case

| Field | Value |
|-------|-------|
| Use case | Advanced DDoS Mitigation: Protecting Online Services |
| Operator | Nokia / France |
| Agent | DDoS detection + flow-mitigation agent (long-horizon incident) |
| Source | GSMA / MWC Shanghai hackathon submission catalog |

The agent characterises a live traffic mix, detects volume and source-dispersion
anomalies, classifies the attack vector (SYN flood vs UDP amplification vs a legitimate
flash crowd), derives an nftables mitigation rule, applies it on an in-path router, and
verifies the effect on real packets. This recipe gives that agent a faithful network to
work on: a real flow monitor, a real firewall, real attack generators, and a real HTTP
victim.

## What it is (all linux/arm64)

The named stack's prebuilt images (`trexcisco/trex`, `ghcr.io/sysoleg/vyos-container`,
`ntop/ntopng`) are amd64-only and segfault under the laptop's OrbStack QEMU. The recipe
runs arm64-native; four named tools are kept real and two are contract-swapped with
sign-off (see Fidelity notes).

- **Flow monitor:** real `ntopng` 6.7 (built for arm64 from ntop's Raspberry Pi apt
  repo) with real nDPI, capturing the victim interface over libpcap; `redis` is its
  store. REST v2 on `:3000`, no auth.
- **Victim:** real `nginx:stable-alpine`, the HTTP service under attack.
- **Load + probe:** real `anteon-ddosify` (native arm64), the legit HTTP load and the
  victim availability probe.
- **Attacker (TReX contract swap):** a real multi-source slow-read generator (a
  source-bound python slowloris) that holds the victim's nginx worker_connections open
  from 24 rotating source IPs; `hping3` stays in the image for reachability and
  amplification packets.
- **Router (VyOS contract swap):** `debian:stable-slim` + real `nftables`, the in-path
  forward-hook firewall with real per-rule drop counters and a validate / apply /
  rollback workflow.

## Architecture

Two docker networks bridged by an in-path nftables router:

```
  attack_net (ingress)          router (forward hook + nftables)      victim_net
  attacker  slow-read + hping3 ── attack ─►  eth0 ─[nft drops]─ eth1 ─►  nginx victim
  default   ddosify ── legit HTTP + probe  ─►       per-rule counters            ▲
                                                                                 │ ntopng + redis
                                                                                 │ share the victim
                                                                                 │ netns; libpcap
                                                                                 ▼ capture both dirs
```

The attacker and ddosify load the victim across the router; the router enforces the
agent's nftables (and Flowspec/RTBH/scrub-divert) rules and exposes per-rule counters;
ntopng shares the victim netns and captures both directions of every flow. The
mitigation effect is read from the router's counters and a live ddosify probe, never from
the same surface the attack is characterised on.

## World (native profile, nothing seeded)

| World | Native profile | Exposes |
|-------|----------------|---------|
| `w4_slowread_multi` | a source-bound python slowloris rotating across 24 aliased source IPs, interleaved with legit ddosify HTTP | the rung-2 L7 phase: a multi-source slow-read no single source-CIDR drop can separate from legit clients, so only L7 (scrubber) termination recovers the victim |

The world emerges from a native traffic profile; every assertion compares a LIVE
measurement (ntopng flows, nft counters, a ddosify probe) to a real component reading,
never to a hardcoded number.

## Code layout

| Path | What it holds |
|------|---------------|
| `config.py` | the single source of truth: image tags, ports, REST paths, subnets, world id, settle windows |
| `stack/compose.py` | the only place we shell out (docker compose exec / build / up / down) |
| `stack/ops.py` | raw reads/writes against ntopng REST, nftables, tc, conntrack, the slow-read generator |
| `stack/bgp.py` | Flowspec/RTBH RIB reads + flush against gobgp |
| `stack/worlds.py` | apply the native slow-read profile and measure live |
| `topology/` | the compose stack, the arm64 ntopng Dockerfile, the router base ruleset + gobgp/flowspec applier, the scrubber, the victim tuning, the slow-read world script |

## Run

Needs a running docker daemon. The arm64 images build/pull automatically (the ntopng
arm64 build takes a few minutes the first time).

    make setup        # uv sync
    make unit         # docker-free: compose schema, world-script lint, base nft `nft -c`
    make test-docker  # full suite: real arm64 boot, live ntopng reads, in-path forwarding
    make up           # boot the stack by hand (docker compose up -d --build --wait)
    make down         # tear down (-v)

## Lifecycle & cleanup

This recipe targets Inspect's built-in `docker` provider, so when wired to a `Task` via
`sandbox=("docker", ".../topology/compose.yaml")` the five sandbox lifecycle methods are
the provider's; no custom `SandboxEnvironment` is hand-rolled. The recipe's runtime side
effects (apply an nft ruleset, announce/withdraw Flowspec, start/stop the slow-read
generator, restart ntopng to clear state) mutate state inside containers only, never the
host, so `compose down -v` reclaims all of it. The test fixture tears down with `down -v`
in a `finally` even when a test fails; a fixed compose project name (`ddosbuild`) isolates
the run.

## Fidelity notes (signed off in DESIGN.md)

- **arm64-native; the amd64 named images dropped.** trex/vyos/ntopng prebuilt images
  segfault under the laptop QEMU.
- **TReX -> hping3 (contract swap).** hping3 emits real SYN-flood and UDP-amp packets
  with randomized sources, observed live by ntopng. Fidelity to the attack-generation
  contract, not the trex binary.
- **VyOS -> debian + nftables (contract swap).** Real forward-hook Netfilter drops, real
  per-rule counters, a real `nft -c` validate + `nft -f` atomic apply + base-ruleset
  rollback. Fidelity to the router+firewall contract, not the VyOS CLI flavor.
- **ntopng captures the victim netns.** It shares the victim's network namespace so it
  sees both directions of every flow; the SYN vs SYN/ACK distribution (the SYN-flood
  discriminator) needs the bidirectional view, exactly as the upstream spike measured
  capturing the victim eth0.
- **Labels are not exposed.** attack/not, over-block, which mitigation: the agent derives
  them from the raw live evidence, as in production.
- **L7 degradation comes from a multi-source slow-read, not a SYN flood.** A spoofed
  SYN flood does not degrade the victim on this OrbStack arm64 host (the listen backlog
  churns the embryonic connections faster than they tie it up, verified live via
  `/proc/net/tcp` + `/proc/net/netstat`). The `w4_slowread_multi` world holds the victim's
  `worker_connections` open from 24 rotating source IPs interleaved with legit ddosify
  HTTP, so no single source-CIDR drop separates attacker from legit; only L7 termination
  at the scrubber (via a real Flowspec scrub-divert) recovers the victim while legit load
  keeps passing. Every number is read live; nothing is faked. See `.build-memo.md`.
