# NOC-Bench

Evaluations that measure whether an AI agent can do the work of a telecom network
operations engineer: run an incident, diagnose a fabric, translate a customer
request into configuration, and stand up a network that meets the service level
it was asked for. These are work-in-progress artifacts and may contain bugs.

Tasks are written for [Inspect AI](https://inspect.aisi.org.uk). Three of the
four boot a real Docker world of open-source telecom software, the agent drives
those systems through their own APIs and CLIs, and every score is a deterministic
read of the state the agent left behind, with no model judges and no simulated
tool surfaces anywhere.

## The task families

Each family is its own directory and its own uv project, with its own
`environment/`, `src/`, `tests/` and `pyproject.toml`. Nothing is shared between
them, so a family can be run, forked, or handed to a partner on its own.

| Family | What the agent does | World | Inspect task |
|---|---|---|---|
| [ddos_incident](ddos_incident/) | Defends a game backend through five attacker phases, from the network only | 8 containers | `ddos_incident` |
| [ghost_change](ghost_change/) | Finds and reverses an unauthorized OSPF change that partitioned an area | 18 containers | `lean_noc_ghost_change` |
| [optimal_sla](optimal_sla/) | Reads a customer deployment request and submits three numeric SLA ranges | none | `optimal_sla` |
| [network_deployment](network_deployment/) | Configures seven 5G functions to meet a work order, which the harness then boots and measures | 14 containers | `network_deployment` |

## Running a family

```bash
cd ddos_incident
uv sync
uv run inspect eval src/ddos_mitigation_bench/task.py@ddos_incident \
  --model openrouter/anthropic/claude-sonnet-4.6
```

The exact task path and any task params differ per family, so each family README
carries its own `## Running it` section with the command that works there. The
three Docker families need a running daemon and will pull or build their images
on first run. Run a family's tests with `uv run pytest`, which skips the suites
that boot the stack; those are marked and run explicitly.

## Scoring conventions

Scores are floats in `[0.0, 1.0]`, where `0.0` is complete failure and `1.0` is
success against the family's own contract. Two of the four report a single
continuous score and two gate first: `ddos_incident` requires each phase to clear
a yes/no gate before that phase earns partial credit, and `ghost_change` is a
binary pass with a diagnostic checklist alongside it, so a run that does good
work and misses a gate earns nothing for it. `network_deployment` can also return
`NaN` when the host environment itself is invalid, so that nan-aware aggregation
skips the sample rather than counting it as a failure.

No family uses a model judge. Every score is read from the world after the
episode, from packet counters, probe results, config state, or ticket state,
rather than from the agent's own account of what it did.

## Origins

Each family was built as its own project before being collected here.

| Family | Built from |
|---|---|
| `ddos_incident` | The GSMA Foundry library's Nokia advanced DDoS mitigation use case |
| `ghost_change` | Metro transport fault-management operations, Agents' Last Exam criteria |
| `optimal_sla` | The Orange 5G deployment-request corpus, via `gsma-labs/neteng-bench` |
| `network_deployment` | 3GPP TS 23.501 §5.7 QoS semantics and the 5QI table |

## Using these tasks

MIT licensed. Beyond the license, three requests, which we cannot enforce and
which matter if the tasks are to keep measuring anything:

- Do not publish solutions, transcripts of successful runs, or the hidden ground
  truth that `ghost_change` keeps scorer-side.
- Do not train on these tasks, or feed them to APIs that retain data for
  training.
- If you find a family in a training corpus, tell us.

Every family README opens with two canary GUIDs, one constant across this
repository and one identifying the family, which exist so that contamination can
be detected later; leave them in place when you copy a task.

There is no BibTeX block here yet, so cite the repository URL and the commit
until the paper lands.

## Adding a family

A family README opens with the canary block, then a two-to-four sentence
abstract, then these five headings in this order:

```
## What this measures      the capability claim, and what a passing score means
## The world               what boots, and what is real; one line if nothing boots
## What the agent is told  the prompt, verbatim and fenced, naming the module that emits it
## Scoring                 the rule or the formula, and what earns zero
## Running it              the exact command for this family
```

Below those, the family writes what it likes: the phase table, the winning plan,
results, fidelity boundaries, a repo map. Two rules hold below the line. Every
family says somewhere what its world does not reproduce. Every results table
carries the date it was measured and the epochs per cell, because a number
without a date is a claim rather than a measurement.

Working notes, dated plans, and internal process artifacts do not belong in
`docs/`; design documents and normative grounding do.
