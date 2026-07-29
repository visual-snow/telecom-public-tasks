# NOC-Bench

Evaluations that measure whether an AI agent can do the work of a telecom
network operations engineer: run an incident, diagnose a fabric, translate a
customer request into configuration, and stand up a network that meets the
service level it was asked for.

Four task families, one directory each. Every family is self-contained: its own
environment, its own tests, its own `pyproject.toml`. Nothing is shared between
them, so a family can be run, forked, or handed to a partner on its own.

Tasks are written for [Inspect AI](https://inspect.aisi.org.uk). Three of the
four boot a real Docker world of open-source telecom software; the agent drives
those systems through their own APIs and CLIs, and every score is a
deterministic read of the state the agent left behind. No model judges, no
simulated tool surfaces.

## Layout

```
ddos_incident/          one long DDoS incident, five attacker phases
ghost_change/           an unauthorized OSPF change that partitioned an area
optimal_sla/            customer request -> three numeric SLA ranges
network_deployment/     operator work order -> a booted, measured 5G network
```

Each family directory holds:

| Path | What it is |
|---|---|
| `README.md` | The family's design document: what it measures, the world, the scoring contract |
| `src/` | The Inspect task, tools, and scorer |
| `environment/` | The Docker world the family boots (absent for `optimal_sla`) |
| `tests/` | Unit and static tests; Docker-booting tests are marked and skipped by default |
| `pyproject.toml` | Standalone project; registers the task with Inspect |

## Running a family

Each directory is its own uv project.

```bash
cd ddos_incident
uv sync
uv run inspect eval src/ddos_mitigation_bench/task.py@ddos_incident \
  --model openrouter/anthropic/claude-sonnet-4.6
```

The three Docker families need a running daemon and will pull or build their
images on first run. Run their tests with `uv run pytest`; add `-m docker` to
include the suites that boot the stack.

## Task Family Summaries

### 1. **Run a Multi-Phase DDoS Incident**

- **Directory:** `ddos_incident` | **Version:** 0.1.0
- The agent is the on-call engineer at a carrier during one continuous DDoS
  incident. A scripted attacker moves through five phases: recon, DNS
  reflection, a SYN-flood switch, an L7 slow-read, and a fade-then-feint. The
  agent watches a real FastNetMon alert feed and ntopng's REST API from a bash
  seat, then defends from the network only: BGP flowspec rules, RTBH, or
  diverting to a scrubbing proxy. It has no shell on the victim. Each phase is
  graded in its own time window from the router's own packet counters and an
  independent availability probe, so the headline metric is whether a model
  clears every phase, not its average.
- **Environment:** 8 containers; nginx victim, hping3 and a multi-source
  slow-read generator as attackers, nftables router, GoBGP, ntopng, FastNetMon,
  haproxy scrubber, ddosify load and probe
- **Task:** "ddos_incident" (network_operations, incident_response)

### 2. **Diagnose an Unauthorized Change**

- **Directory:** `ghost_change` | **Version:** 2.0.0
- Overnight, a config change from a cancelled change window was applied anyway:
  an OSPF parameter change on `dist-lon` killed the adjacency, partitioned the
  area, and took enterprise VPNs down. The agent holds the on-shift transport
  engineer's seat with nothing but bash, ssh, curl, and vtysh. It must work the
  alarm storm in Zabbix, scope the blast radius in the GLPI CMDB, localize on
  the routers, diff the running config against the config archive, confront the
  engineer who made the change in Mattermost (he denies it until shown the
  diff), get emergency approval, fix it, and close the P1 with an honest RCA.
  The ground truth lives only in the scorer; the prompt is symptoms-only, pinned
  by a leak test.
- **Environment:** 18 containers; 4 FRR routers with real SNMP traps and syslog,
  Zabbix 7.0, GLPI 10.0.26, Mattermost 10.11 with four scripted colleagues
- **Task:** "lean_noc_ghost_change" (network_operations, incident_response)

### 3. **Extract SLA Ranges from a Customer Request**

- **Directory:** `optimal_sla` | **Version:** 1.0.0
- Given a multi-paragraph natural-language deployment description from a real
  operator corpus, the model submits `[min, max]` ranges for the three
  parameters that drive 5G slice provisioning: end-to-end latency, per-device
  uplink, and per-device downlink. Scored by EVi on each endpoint: full credit
  inside the ground-truth range, continuous decay outside. Hedging with a wide
  range is penalised at both ends. The only family with no Docker environment.
- **Samples:** 24 (default), with a 7-sample normalizer subset and a 120-sample
  phrasing-robustness variant
- **Task:** "optimal_sla" (general_reasoning, telecom_domain_knowledge)

### 4. **Deploy a 5G Network to Meet a Work Order**

- **Directory:** `network_deployment` | **Version:** 1.0.0
- The agent gets an operator work order in plain language, infers the 3GPP
  service class, and configures seven network functions from scratch: NRF, AMF,
  SMF, UPF, gNB, UE, and a subscriber record with its QoS profile. It sees no
  measurements while it works, and identifiers must stay coherent across all
  seven configs or the network will not boot. After it finalises, the harness
  compiles the configs into a clean Open5GS + UERANSIM sandbox, brings the
  functions up in dependency order, establishes a PDU session, applies the
  per-sample impairment profile, and measures latency and throughput against
  bounds drawn from the 3GPP TS 23.501 5QI tables. ~5 minutes per sample.
- **Environment:** 14 containers; Open5GS control and user plane, UERANSIM gNB
  and UE, MongoDB, iperf3
- **Samples:** 8 operator work orders spanning URLLC control, high-throughput
  media, mMTC sensing, and mixed service classes
- **Task:** "network_deployment" (software_engineering, telecom_domain_knowledge)

## Origins

Each family was built as its own project before being collected here.

| Family | Built from |
|---|---|
| `ddos_incident` | The GSMA Foundry library's Nokia advanced DDoS mitigation use case |
| `ghost_change` | Metro transport fault-management operations, Agents' Last Exam criteria |
| `optimal_sla` | The Orange 5G deployment-request corpus, via `gsma-labs/neteng-bench` |
| `network_deployment` | 3GPP TS 23.501 §5.7 QoS semantics and the 5QI table |
