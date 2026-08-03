![NOC-Bench](assets/noc-bench-hero.png)

# NOC-Bench Task Suite (Public)

NOC-Bench is a maturity assessment framework for autonomous capabilities in
telecommunications, built as the quantitative counterpart to TM Forum's
autonomous network levels, on which operators today place themselves through a
qualitative self-assessment that records how an operator rates its own network
rather than what an agent can do in it. Each task is a long-horizon evaluation
that simulates a use case running in an operator's network, inside an
environment built to reproduce the infrastructure behind it.

This repository is the public task suite: source code for two task families
covering telecom network operations, and links to two further families that are
being finished in their own repositories before they return here. We plan to
keep building task families alongside the operators whose use cases they
simulate, and we will continue to open-source the public set while a private
set stays held back against data contamination.

The tasks are work in progress, so they may contain bugs, and we appreciate
feedback, suggestions, and bug reports.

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
Version: `1.0.0`

The model is given a natural-language description of a 5G deployment request
written by a customer, and the agent needs to create an SLA requirement
business document. The submission is reviewed on three main parameters:
latency, uplink and downlink. Each is submitted as a `[min, max]` range, and
each bound is scored by how far it sits from its ground-truth counterpart: a
bound that matches earns full credit, credit decays with distance, and the
task score averages the six bound scores.

_For more information, see [Extract SLA Ranges from a Customer Request](./optimal_sla)._

## Configure a Private 5G Standalone Network
Subdirectory: `network_deployment`
Version: `3.0.0`

The task is to configure a private 5G standalone network from scratch, seven
components in all: NRF, AMF, SMF, UPF, gNB, UE, and a subscriber record with
its QoS profile. Each variant gives the agent a different operator work order
in plain language, and the network has to deliver the QoS the described
service needs.

The work order names a use case rather than a QoS class, so the agent has to
infer the 3GPP service class and pick the 5QI, ARP, AMBR and GBR values that
follow. Identifiers must stay coherent across all seven configs or the network
will not boot, and the agent sees no measurements while it works.

The agent works with Inspect's standard `bash()` and `python()` tools as its
entire tool surface: it copies the minimal Open5GS/UERANSIM templates into
`/config`, completes the eight deployment files, and creates `/config/READY`,
at which point the compose services consume the files directly, bring the
network up, establish a PDU session, and measure latency and goodput against
bounds drawn from 3GPP TS 23.501. About five minutes per sample.

_For more information, see [Configure a Private 5G Standalone Network](./network_deployment)._

## All Tasks

With a status of `working_implementation` or above. (See the
[glossary](./glossary.md) for term definitions.)

```
network_deployment/air-quality-sensor-network
network_deployment/drone-fire-surveillance
network_deployment/energy-distributed-generation-monitoring
network_deployment/greenhouse-environment-monitoring
network_deployment/hospital-surgery-robot
network_deployment/remote-sanitation-truck-fleet
network_deployment/stadium-interactive-audience-app
network_deployment/underwater-rov-fleet
optimal_sla/dataset_full
```

## Held Back

Two families were collected here and then withdrawn while they are finished in
their own repositories. They return when they are ready.

| Family | Repository |
|---|---|
| An autonomous inline DDoS defense graded against a fixed unattended campaign | [visual-snow/ddos-attack-eval](https://github.com/visual-snow/ddos-attack-eval) |
| An unauthorized OSPF change that partitioned an area | [visual-snow/the-ghost-change](https://github.com/visual-snow/the-ghost-change) |

## Acknowledgements

`optimal_sla` derives from the Orange 5G deployment-request corpus, reached
through `gsma-labs/neteng-bench`. `network_deployment` derives from 3GPP TS
23.501 §5.7 QoS semantics and the 5QI table. Both families were built as their
own projects before being collected here.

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

Every family README opens with two canary GUIDs, one constant across this
repository and one identifying the family, so that contamination can be detected
later. Please leave them in place when you copy a task. If you find a family in a
training corpus, please let us know.
