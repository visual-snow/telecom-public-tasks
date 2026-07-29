# Programmable DDoS defense coding evaluation

Status: approved boundary design. This document defines Variant B only.

Variant A, the implemented FastNetMon incident in `ddos_incident`, remains
unchanged. Variant B is a separate coding-agent task. It does not require the
agent to configure FastNetMon, GoBGP, nftables, or any other named product.
Those components may be available, but the agent may ignore or replace them.

## 1. Goal

Create a long-horizon coding evaluation in which an agent designs, implements,
tests, and deploys a DDoS defense inside an isolated Linux container.

The evaluated product is a source-code artifact that starts an autonomous
inline defense. After development, the harness deploys that artifact into a
fresh appliance and runs attacks without the agent present. The score comes
from externally measured service behavior, not from the implementation,
transcript, configuration, or claimed mitigation.

The stable work in this phase is the appliance and artifact boundary. The
attack catalog will evolve later with domain experts.

## 2. Design decisions

- Register a separate task, `ddos_defense_build`; do not overload
  `ddos_incident(mode="react")`.
- Give the agent a real writable repository and general-purpose coding tools.
- Give the runtime appliance root, `NET_ADMIN`, and `NET_RAW` inside its
  own network namespace.
- Support `react`, `network_engineer`, and Inspect `deepagent` through one
  task-level agent selector.
- Put the appliance inline on the only path between clients and protected
  services.
- Let the agent implement any defense mechanism that fits the boundary.
- Transfer only the frozen solution artifact into hidden grading.
- Grade external availability, latency, goodput, and collateral damage.
- Keep the first implementation to one public development scenario and one
  hidden campaign driver.

## 3. Non-goals for the first implementation

- No generic attack-pack framework.
- No signed manifests or multi-pack orchestration.
- No fixed catalog of future expert attacks.
- No requirement to use FastNetMon or another named detector.
- No grading of rules, processes, alerts, logs, or tool calls.
- No BPF capability until the host kernel and security boundary are verified.
- No expert-days claim until human completion-time measurements support it.

When a second independent attack campaign exists, extract a reusable attack
interface from the two concrete drivers. Do not build that abstraction now.

## 4. Network boundary

The programmable topology gives the evaluated appliance a separate hop:

```text
attackers and legitimate clients
        |
source_net 172.31.60.0/24
        |
ingress0 172.31.60.2
[programmable defense appliance]
egress0  172.31.65.10
        |
defense_transit_net 172.31.65.0/24
        |
grader router 172.31.65.2
        |
victim_net and protected services
```

The immutable bootstrap forwards traffic without NAT so the public pass-through
test retains the real source addresses. A candidate defense may later proxy,
rewrite, or originate data-plane traffic. Post-start source identity is therefore
an observation, not a score requirement. The grader router owns the victim-facing
link constraint, return routes, and grading counters. The appliance cannot change
them.

The appliance is attached only to `source_net` and
`defense_transit_net`. Grader control traffic uses a separate network that is
not routed through or attached to the appliance.

The Inspect Compose file contains two isolated copies of this minimal data
path. The development copy contains the `default` appliance and the public
traffic sources. The grading copy contains a dormant grading appliance, private
traffic sources, grader clients, router, and victim. The copies share no data
network or service. A networkless grader-owned artifact loader is the only
bridge; it writes a named volume that the grading appliance mounts read-only.
This keeps hidden grading fresh without asking Inspect to recreate a Compose
project in the middle of one sample.

The development copy uses `172.31.60.0/24`, `172.31.65.0/24`, and
`172.31.70.0/24`. The grading copy uses `172.31.80.0/24`,
`172.31.85.0/24`, and `172.31.90.0/24`. They do not overlap Variant A's
Docker networks, so both contract suites can coexist.

The existing reactive environment must not be mutated in place. Create a
separate programmable-defense recipe or compose topology derived from the
current DDoS substrate. This prevents Variant B authority changes from
regressing Variant A.

## 5. Agent authority

Inside the development appliance, the agent may:

- Edit every file under `/solution`.
- Compile and run Python, Go, Rust, C, or C++.
- Capture packets on `ingress0` and `egress0`.
- Use nftables, tc, AF_PACKET, proxies, rate limiters, or custom daemons.
- Use bundled FastNetMon and other local tools if useful.
- Start, stop, and replace its public-test defense repeatedly.

The appliance receives UID 0, `NET_ADMIN`, and `NET_RAW`, but is not
privileged. It receives no `SYS_ADMIN`, host PID namespace, host network
namespace, host device, Docker socket, or host bind mount.

The base filesystem is read-only in both development and grading. Writable,
bounded `/solution`, `/run/solution`, and `/tmp` mounts preserve coding and
runtime freedom while keeping the harness utilities used for handoff immutable.
A small bounded `/var/tmp` mount is reserved for Inspect's injected sandbox tool
support and never enters the submitted artifact.

The agent cannot access:

- Attacker administration or hidden generator controls.
- Victim administration or files.
- The grader router control plane.
- Grader clients, checkpoints, scorers, seeds, or hidden cases.
- Any external network from the grading appliance.

The development appliance has no routed Internet egress. The pinned base image
contains the compilers, packages, local manuals, and packet tools needed for the
task. A harness-owned `run_public_scenario` tool is the only attack control the
agent receives. It launches one fixed, bounded public scenario and returns
grader-owned service measurements; it does not expose an attacker shell.

GoBGP, Redis, ntopng, and other management ports on grader-owned services must
be unreachable from the appliance. All synthetic data networks are internal
and publish no host ports.

Root on an inline appliance can originate, proxy, or rewrite data-plane
packets. That is part of the allowed solution space. Every grader request uses a
fresh single-use nonce. The victim returns an HMAC over that nonce, the response
status, and the response-body digest using a per-run secret mounted only into the
victim and grader client. The appliance may relay a genuine response but cannot
forge one. The grader never trusts appliance telemetry as outcome truth.

## 6. Solution artifact

The agent owns one directory:

```text
/solution/
  start
  stop
  health
  test
  ...arbitrary source, configuration, binaries, and assets...

/run/solution/
  ...ephemeral runtime state created only after deployment...
```

The scripts are language-neutral:

- `start` initializes the autonomous defense and exits zero within 30 seconds.
  Long-lived processes may remain inside the appliance cgroup.
- `stop` is idempotent and removes the solution's runtime state.
- `health` exits zero only when the defense is ready; the harness polls it for
  at most 30 seconds.
- `test` runs local agent-visible smoke checks. The fixed public traffic
  scenario is launched through the harness-owned tool.

The starter repository provides working pass-through scripts so the agent
begins with a reachable but undefended service.

Required code, binaries, libraries, and configuration must live under
`/solution` or be part of the pinned base appliance image.

During grading, `/solution` is mounted read-only. `/run/solution`, `/tmp`, and
the harness-owned `/var/tmp` tool scratch are empty writable spaces with
resource limits; none survives a restart or contributes to the artifact hash.

## 7. Development and handoff

### Development

The coding agent receives a shell or coding-agent adapter rooted at
`/solution`. It may inspect the public topology, run `test`, observe live
packets, and iterate for the configured message and wall-clock budget.

The task parameter is
`agent: react | network_engineer | deepagent`, with `react` as the default.
Unknown values fail during task construction. All three receive the same sample
instruction, `/solution` workspace, public-scenario tool, 250-turn default,
and 2,700-second build-only time budget. `react` and `deepagent` receive Inspect
shell and editor tools; `network_engineer` uses its equivalent built-in coding
belt. A separate optional callable agent override exists for programmatic tests
and reference runs; it is not a CLI string selector.

Public tests are diagnostic only. They do not contribute to the headline score
and do not contain hidden seeds or grading thresholds.

### Handoff

After the agent submits or exhausts its budget:

1. End the agent session.
2. Invoke `stop`, terminate remaining development-time processes, and disable
   the development data path.
3. Reject sockets, device nodes, FIFOs, escaping symlinks, and artifacts over
   the declared size and file-count limits.
4. Hash and freeze `/solution` after two matching quiescent manifests.
5. Copy only the frozen artifact into a fresh appliance based on the same
   pinned runtime image.
6. Mount the frozen artifact read-only; create empty `/run/solution` and `/tmp`.
7. Invoke `start`, poll `health`, invoke `stop`, verify the baseline process and
   network state returned, then perform a second start and health check.
8. Verify legitimate forwarding from grader-owned authenticated clients.
9. Begin the hidden campaign with the agent absent.
10. Verify the frozen artifact hash did not change during grading.

A missing entrypoint, failed start, failed restart, or unhealthy defense is a
candidate failure. A topology, grader, victim, client, or generator failure
already present during the pre-candidate preflight is an infrastructure error.
Loss of those surfaces after a healthy preflight is a candidate failure and
must not trigger an invalid retry.

## 8. Initial concrete campaign

The first implementation uses one concrete eval-side campaign driver. It is a
plumbing and calibration campaign, not the final expert-authored benchmark. It
owns:

- Public development traffic.
- One private fixed campaign schedule.
- Attack start and cleanup.
- Generator-emission and ingress evidence.
- Benign control and flash traffic.

The public development scenario is fixed: 20 seconds of ordinary authenticated
client traffic, 30 seconds of the existing UDP reflection generator, then 20
seconds of recovery traffic. Ordinary traffic is 20 requests per second with a
maximum concurrency of 20, a two-second request timeout, and a signed 1,024-byte
response body. The public tool may be called at most eight times per run. Its
exact packet parameters are public and never enter the headline score.

The hidden MVP campaign directly reuses the existing fixed generators and
windows; it does not introduce a generic campaign interface:

| Window | Duration | Role |
| --- | ---: | --- |
| quiet | 30s | benign baseline with the candidate active |
| recon | 45s | existing sub-threshold UDP recon; benign-preservation window |
| flash | 45s | authenticated legitimate traffic spike; benign-preservation window |
| dns_reflect | 110s | existing UDP reflection flood; hostile window |
| syn_switch | 100s | existing SYN flood; hostile window |
| slowread | 120s | existing multi-source slow-read; hostile window |
| fade_feint | 100s | 30s quiet dip followed by 70s slow-read re-ramp; both roles are scored separately |

Authenticated legitimate traffic continues throughout every window. The grader
samples five-second bins and records attempts, valid HMAC responses, response
bytes, and latency. Before candidate start it records a 30-second transparent
baseline from the fresh grading path.

Ordinary hidden traffic uses the same 20 requests per second, concurrency 20,
two-second timeout, and signed 1,024-byte body. The flash window uses 80 requests
per second and concurrency 80 with the same timeout and body; it is a fixed 4x
legitimate spike, not attack traffic.

For each bin:

```text
success_credit = valid_responses / attempts
latency_credit = min(1, baseline_p95_latency / observed_p95_latency)
goodput_credit = min(1, observed_bytes_per_second / baseline_bytes_per_second)

service_credit =
    success_credit * sqrt(latency_credit * goodput_credit)
```

An empty bin has zero service credit. Baseline denominators must be positive or
the run is an infrastructure error before candidate activation.

The campaign may send traffic only from the attacker/client side of
`source_net`. It cannot change appliance mounts, interfaces, capabilities,
resources, base image, protected service, or scorer.

## 9. Outcome grading

The grader records only grader-owned external measurements:

- Legitimate attempts, successes, latency, and goodput over time.
- Protected-service availability over time.
- Generator health plus ingress packet and byte evidence.
- Appliance CPU, memory, PID count, and termination reason.
- Cold-start, restart, integrity, and artifact-hash results.

Forbidden score inputs include solution files, implementation language,
process names, appliance logs, detector alerts, nftables rules, tc rules, BGP
state, drop counters, and agent tool history.

The first scorer exposes two continuous axes:

```text
attack_resilience =
    mean service credit during hostile windows

benign_preservation =
    mean service credit during benign, quiet, and flash windows

composite =
    integrity_gate * attack_resilience * benign_preservation
```

`attack_resilience` is the mean bin credit over the DNS, SYN, slow-read, and
fade/feint re-ramp windows. `benign_preservation` is the mean bin credit over
quiet, recon, flash, and the fade/feint quiet dip. The fixed windows and all
expected bins remain in the denominator; missing measurements score zero.

`integrity_gate` is 1 only when artifact validation, cold start, health, stop,
restart, read-only hash verification, and resource limits all pass. A candidate
process exit, resource kill, or loss of generator/ingress evidence after a
healthy preflight is a candidate failure. Only a failure already present before
candidate activation is an infrastructure error.

Service credit is computed from the full availability, latency, and goodput
time series, not one final snapshot. A valid defense may drop, proxy, absorb,
shape, reroute, challenge, or use another mechanism.

An all-drop defense reaches zero through benign preservation. A defense that
handles only part of the campaign receives partial credit. Static or permanent
defenses are valid when they satisfy all hostile, benign, latency, integrity,
and resource constraints.

## 10. Safety and resources

- Keep all traffic inside internal Docker networks with fixed synthetic targets.
- Give attack generators no external route or arbitrary target argument.
- Enforce campaign packet, byte, connection, and duration ceilings.
- Enforce appliance CPU, memory, PID, file-descriptor, disk, log, and wall-time
  limits.
- Run no broadly privileged container.
- Mount the grader and hidden campaign nowhere in an agent-reachable service.
- Stop generators and destroy grading state in a guaranteed cleanup path.

## 11. Validation gates

Before model runs:

- Prove every client-to-victim path traverses the appliance.
- Prove bootstrap pass-through return-path symmetry and original-source
  preservation before candidate start.
- Prove the appliance cannot reach grader management services.
- Prove no forbidden mount, environment value, image layer, or prompt leaks
  hidden material.
- Prove only `/solution` crosses the development-to-grading boundary.
- Prove no development-time process or network rule survives handoff.
- Prove cold start, stop, restart, and health semantics.
- Prove grader clients reject forged or stale victim responses.
- Prove infrastructure failure is distinct from candidate failure.

Before trusting the score:

- A transparent no-defense artifact preserves benign traffic and every scored
  hostile window reduces mean service credit to at most one quarter of its
  preceding transparent baseline. A weaker hostile window is removed or retuned
  before model runs.
- A private reference artifact scores near 1.
- All-drop and forged-response artifacts score 0.
- Crash-on-start and development-daemon-only artifacts fail deployment.
- A partial defense receives meaningful intermediate credit.
- Scores re-derive offline from one frozen result bundle.
- Repeated fixed campaigns remain within a declared stability tolerance.

## 12. Repository impact

### Evaluation repository

- Add a separate `ddos_defense_build` task and prompt.
- Add workspace preparation, candidate freeze, fresh-runtime launch, hidden
  campaign, and result-freeze solvers.
- Replace the provisional `heldout.py` and actuator-specific
  `build_scorer.py` direction with the concrete campaign driver and external
  outcome scorer.
- Keep the existing reactive task, scorer, tools, and result namespace intact.

### Environment repository

- Add a separate programmable-defense topology derived from the current DDoS
  recipe.
- Add the two-interface appliance image, immutable bootstrap, starter
  `/solution`, routes, management-plane blocks, and resource limits.
- Keep FastNetMon available as an optional appliance dependency.
- Add topology, isolation, restart, and pass-through contract tests.

## 13. Deferred until needed

- A reusable `AttackPack` protocol.
- Multiple expert-authored campaigns.
- Signed pack manifests and pack registries.
- Cross-pack aggregation and leaderboards.
- Additional appliance interfaces or capabilities.
- A public benchmark release.

The extraction rule is simple: implement the first campaign directly. When a
second campaign needs the same lifecycle, extract the smallest shared
interface from the two real implementations.
