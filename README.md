# NOC-Bench Task Suite (Public)

This repo contains:
1. Source code for a set of 2 task families covering telecom network operations.
2. Two further families held back while they are finished in their own
   repositories.

We intend for these tasks to serve as evaluation material aimed at measuring
whether AI agents can do the work of a telecom network operations engineer:
reading what an operator or customer asked for in ordinary language and turning
it into a network configuration that meets it.

Please note that these tasks are work-in-progress products. They may contain bugs
or issues. We appreciate any feedback, suggestions, or bug reports.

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

### Running Tasks Without Docker

`optimal_sla` needs nothing but an API key. Install the family's dependencies,
then run it with `inspect eval` (by default all samples in the family will run;
you can select one with `--sample-id`):

```bash
cd optimal_sla
uv sync
uv run inspect eval src/optimal_sla/task.py@optimal_sla \
  --model openrouter/anthropic/claude-haiku-4-5
```

Task variants are selected with `-T`, and each family README lists its own:

```bash
uv run inspect eval src/optimal_sla/task.py@optimal_sla \
  --model openrouter/anthropic/claude-haiku-4-5 \
  -T dataset_path=src/optimal_sla/datasets/eval_subset.json
```

### Running Tasks with Docker

`network_deployment` boots a Docker Compose stack of Open5GS and UERANSIM per
sample, so it needs a running Docker daemon and will pull or build its images on
first run:

```bash
cd network_deployment
uv sync
uv run inspect eval src/network_deployment/task.py \
  --model openrouter/anthropic/claude-sonnet-4.6 \
  --limit 1
```

Interrupted runs can leave sandbox residue. Remove it with
`inspect sandbox cleanup docker`, and pass `--no-sandbox-cleanup` to
`inspect eval` to keep containers for debugging.

### Running the Tests

Each family's tests run from its own directory. `uv run pytest` runs the suites
that need no Docker; the suites that boot a stack carry the `docker` marker and
are skipped by default.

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

## Citing this Work

There is no BibTeX entry for this suite yet. Please cite the repository URL and
the commit until the paper lands.

# Task Family Summaries
## Extract SLA Ranges from a Customer Request
Subdirectory: `optimal_sla`
Version: `1.0.0`

The model is given a multi-paragraph natural-language description of a 5G
deployment written by a customer, and has to submit the three quantitative SLA
parameters that drive slice provisioning: end-to-end latency, per-device uplink
bit rate, and per-device downlink bit rate. Each is submitted as a `[min, max]`
range and scored by EVi against ground truth on both endpoints.

The customer text names a use case rather than a number, so the model has to
recognise the 3GPP service class behind the description and recall the QoS
profile that class implies. Hedging is not rewarded: a wide range that contains
the ground truth still loses credit at both endpoints.

Three dataset variants ship: 24 samples by default, a 7-sample subset that
exercises the key normalizer, and a 120-sample variant that measures phrasing
robustness. There is no sandbox.

_For more information, see [Extract SLA Ranges from a Customer Request](./optimal_sla)._
#### Key Tasks
| Task Name | Expertise |
|---|---|
| dataset_full | general_reasoning, telecom_domain_knowledge |
| eval_subset | general_reasoning, telecom_domain_knowledge |
| dataset_orange120 | general_reasoning, telecom_domain_knowledge |

## Deploy a 5G Network to Meet a Work Order
Subdirectory: `network_deployment`
Version: `1.0.0`

The agent is given an operator work order in plain language and has to configure
a private 5G standalone network that delivers the QoS the described service
needs, configuring seven components from scratch: NRF, AMF, SMF, UPF, gNB, UE,
and a subscriber record with its QoS profile.

The work order names a use case rather than a QoS class, so the agent has to
infer the 3GPP service class and pick the 5QI, ARP, AMBR and GBR values that
follow. Identifiers must stay coherent across all seven configs or the network
will not boot, and the agent sees no measurements while it works.

After it finalises, the harness compiles the configs into a clean Open5GS and
UERANSIM sandbox, brings the network functions up in dependency order,
establishes a PDU session, applies the sample's impairment profile, and measures
latency and throughput against bounds drawn from 3GPP TS 23.501. About five
minutes per sample.

_For more information, see [Deploy a 5G Network to Meet a Work Order](./network_deployment)._
#### Key Tasks
| Task Name | Expertise |
|---|---|
| air-quality-sensor-network | software_engineering, telecom_domain_knowledge |
| drone-fire-surveillance | software_engineering, telecom_domain_knowledge |
| energy-distributed-generation-monitoring | software_engineering, telecom_domain_knowledge |
| greenhouse-environment-monitoring | software_engineering, telecom_domain_knowledge |
| hospital-surgery-robot | software_engineering, telecom_domain_knowledge |
| remote-sanitation-truck-fleet | software_engineering, telecom_domain_knowledge |
| stadium-interactive-audience-app | software_engineering, telecom_domain_knowledge |
| underwater-rov-fleet | software_engineering, telecom_domain_knowledge |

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
optimal_sla/dataset_orange120
optimal_sla/eval_subset
```

## Held Back

Two families were collected here and then withdrawn while they are finished in
their own repositories. They return when they are ready.

| Family | Repository |
|---|---|
| One long-horizon DDoS incident, five attacker phases | [visual-snow/ddos-attack-eval](https://github.com/visual-snow/ddos-attack-eval) |
| An unauthorized OSPF change that partitioned an area | [visual-snow/the-ghost-change](https://github.com/visual-snow/the-ghost-change) |

## Acknowledgements

`optimal_sla` derives from the Orange 5G deployment-request corpus, reached
through `gsma-labs/neteng-bench`. `network_deployment` derives from 3GPP TS
23.501 §5.7 QoS semantics and the 5QI table. Both families were built as their
own projects before being collected here.
