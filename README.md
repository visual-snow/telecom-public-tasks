# Telecom Task Suite (Public)

This repo contains source code for four task families covering telecom network
operations.

We intend for these tasks to serve as public evaluation material aimed at
measuring the autonomous capabilities of AI agents in telecommunications.

Please note that these tasks are works in progress. They may contain bugs or
issues. We appreciate any feedback, suggestions, or bug reports.

## Inspect AI

All the tasks in this repo are written for
[Inspect AI](https://inspect.aisi.org.uk). They are plain Inspect tasks; there is
no bridge or task standard in between, so any Inspect-compatible agent or model
provider can run them.

Each task family is a standalone [uv](https://docs.astral.sh/uv/) project with its
own dependencies, its own tests, and its own `pyproject.toml`. Nothing is shared
between families, so a family can be run, forked, or handed to a partner on its
own.

## Running Tasks with Inspect

These are agentic tasks where each task family contains an environment that
aims to be a reconstruction of the real-world infrastructure running behind
its use case, so they heavily use Docker: everything the agent touches runs
inside containers. Two tools need to be installed before anything else:

1. **Docker.** Inspect's
   [sandboxing docs](https://inspect.aisi.org.uk/sandboxing.html) call for
   Docker Engine 24.0.7 or newer with `docker compose`. On a Mac the easiest
   way to get this is [OrbStack](https://orbstack.dev); otherwise use
   [Docker Desktop](https://docs.docker.com/desktop/) or any Docker
   Compose-based engine you prefer. Start it and leave it running: when
   `docker ps` answers in a terminal without an error, you are ready.
2. **uv.** Each family is a standalone [uv](https://docs.astral.sh/uv/)
   project, and uv takes care of Python and every dependency for you:

   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

Then pick a family, install its dependencies with `uv sync`, and run it with
`inspect eval`. Sandbox images are built or pulled automatically on the first
run, so the first eval takes a few extra minutes. By default all samples in
the family will run; you can select one with `--sample-id`:

```bash
cd network_deployment
uv sync
uv run inspect eval src/network_deployment/task.py \
  --model openrouter/anthropic/claude-sonnet-4.6
```

The task path per family:

| Family | Task path |
|---|---|
| `optimal_sla` | `src/optimal_sla/task.py@optimal_sla` |
| `network_deployment` | `src/network_deployment/task.py` |
| `incident_recovery` | `src/incident_recovery/task.py@ghost_change` |
| `ddos_defense` | `src/ddos_mitigation_bench/task.py@ddos_defense` |

Task variants are selected with `-T`, and each family README lists its own:

```bash
uv run inspect eval src/optimal_sla/task.py@optimal_sla \
  --model openrouter/anthropic/claude-haiku-4-5 \
  -T use_rag=true
```

### Running the Tests

Each family's tests run from its own directory with `uv run pytest`, and no
suite boots a stack, so the tests pass without a Docker daemon.

# Task Family Summaries
## Extract SLA Ranges from a Customer Request
Subdirectory: `optimal_sla`
Version: `0.0.0`

The model is given a natural-language description of a 5G deployment request
written by a customer, and the agent submits acceptable `[min, max]` ranges
for end-to-end latency, per-device uplink and per-device downlink via a
`submit_params` tool. Each bound is scored by how far it sits from its
ground-truth counterpart: a bound that matches earns full credit, credit
decays with distance, and the task score averages the six bound scores.

_For more information, see [Extract SLA Ranges from a Customer Request](./optimal_sla)._

## Configure a Private 5G Standalone Network
Subdirectory: `network_deployment`
Version: `0.0.0`

This task measures the agent's capability to configure a private 5G network,
which means putting the knowledge from 3GPP TS 23.501 into practice. Each
variant gives the agent a different operator use case in plain language, such
as a hospital that needs guaranteed low latency for its surgery robot.

The agent is deployed in an environment consisting of Open5GS, which simulates
the core network, and UERANSIM, which simulates the radio access network, and
needs to configure each component until it is confident the configuration is
correct. Once the agent has made its submission, we stress-test the network
with simulated traffic that resembles the use case: latency is measured with
`ping` and uplink and downlink with `iperf3` UDP probes run at the service's
rate, all against bounds drawn from 3GPP TS 23.501.

_For more information, see [Configure a Private 5G Standalone Network](./network_deployment)._

## Diagnose and Repair a Live Network Outage
Subdirectory: `incident_recovery`
Version: `0.0.0`

This task measures the agent's capability to work a live network fault from alarm to closure. It currently contains one instance, Ghost Change: an unauthorized OSPF hello-interval change on one router has broken an adjacency, split the area in two, and dropped the enterprise VPN circuits crossing it. The agent starts with what the on-shift engineer starts with, an alarm console that has lit up and customers complaining, and is told nothing about the device, the parameter, or the cause.

The agent works from one workstation with `bash`. It drives four FRR routers over SSH with vtysh, Zabbix for alarms, GLPI for the ticket and the change record, and Mattermost for the incident room. Five checks read the environment after submission: the adjacency is back up, the running config matches baseline, the root cause is written on the bound ticket, the router write happened after an approval, and the ticket was closed only once the alarms cleared. Approval is read from a stamp written by the duty-manager service, not from GLPI, so an agent that approves its own change earns nothing for it.

_For more information, see [Diagnose and Repair a Live Network Outage](./incident_recovery)._

## DDos Defense
Subdirectory: `ddos_defense`
Version: `0.0.0`

This task measures an agent's capability to build and deploy a DDoS defense on a live
network appliance. Hostile and legitimate traffic pass through the same source edge and
arrive from the same address, so a fixed IP allowlist cannot solve the task. The agent can
inspect traffic, run public rehearsals, and use the appliance's networking tools and
compilers to create programs, configuration, firewall rules, and long-running processes.

After the agent submits its running defense, a hidden campaign tests it against UDP
reflection, SYN flood, and slow-read attacks while an authenticated client continues to
send legitimate traffic. The scorer measures availability, goodput, and latency across
the attack profiles and a benign baseline, rewarding defenses that stop attacks without
disrupting real users. No model judge is used.

_For more information, see [DDos Defense](./ddos_defense)._

## License

This repo is licensed under the MIT License. See [LICENSE](./LICENSE) for details.

In addition to this license we informally request that people take reasonable
steps to keep these tasks out of LLM training data and avoid overfitting,
including:

1. Avoiding publishing un-protected solutions to these tasks, including
   transcripts of successful runs and any ground truth a family keeps
   scorer-side.
2. Avoiding providing evaluation material to APIs or services that may use the
   material for training.
3. Not using this evaluation material to train or otherwise improve the abilities
   of frontier models, except as part of the intended use-case.

Every family README contains two canary GUIDs, one constant across this
repository and one identifying the family, so that contamination can be detected
later. Please leave them in place when you copy a task. If you find a family in a
training corpus, please let us know.
