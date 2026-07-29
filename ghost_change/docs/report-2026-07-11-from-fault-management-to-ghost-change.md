# From `transport_oam` fault management to "The Ghost Change"

Report date: 2026-07-11. Branch: `fix/transport-oam-tool-ergonomics`.

## Executive summary

We replaced a saturating suite of short fault-management tasks (`transport_oam`,
version 4-A) with one long-horizon incident-response episode
(`lean_noc_ghost_change`, version 2-A) inside a live simulated NOC built from
real open-source components. Scoring moved from weighted composites to a binary
pass over five clause-grounded checks plus an unweighted diagnostic checklist.
The eval is calibrated (scripted reference passes 7/7, no-op fails empty, blind
repair fails at exactly 3/7) and produces distinctive per-model and per-scaffold
results: claude-sonnet-5 passes under every scaffold, deepseek-v4-flash and
qwen3.7-plus each pass under exactly one (different) scaffold, gemini-3-flash
and mimo-v2.5 pass under none. A 3-episode-per-cell reliability campaign is in
flight.

## 1. Where we started

`transport_oam` ("Transport O&M: zhejiang fault localization, diagnosis, and
repair") was a decomposition suite: 8 task kinds x 3 seeded OSPF faults, each
sample a minutes-long single-bottleneck exercise (correlate, triage, localize,
diagnose, plan, apply, verify, document) over a 4-router FRR topology, graded
on a submitted answer or the produced network state. It worked, but it had the
problems the redesign was commissioned to fix:

- **Saturation.** Frontier and even mid-tier models maxed out the isolated
  tasks; per-model separation was shrinking.
- **No end-to-end measure.** Passing eight isolated stages does not show a
  model can hold an incident from alarm storm to honest closure; the stages
  handed each model the previous stage's correct output.
- **Thin world.** The agent saw routers and a submission format; no ticketing,
  no monitoring stack, no colleagues, no change process; none of the parts of
  the job where real operational discipline lives.
- **Scoring drift.** Weighted composites kept accreting rows and magic
  numbers that nothing normative backed.

Two kinds were removed on the way out (t6 judge-a-plan, t8 re-check
reachability; version bump to 4-A) before the decision to redesign rather than
patch.

## 2. The redesign brief

The brief (2026-07-10): increase realism by mapping the use case onto a world
assembled from the real open-source components a metro-transport NOC would
run; design from the real human workflow, not from the old eval's shape; one
long-horizon task; difficulty in the scenario, never in the scorer. Grading
follows the Agents' Last Exam verifiability decision tree (arXiv 2606.05405):
deterministic world-reads and binary evidence-anchored probes; no LLM judge.

## 3. The Ghost Change

One episode: overnight, a config change from a *cancelled* change window
(GLPI change CHG-0042, status cancelled) was applied anyway to a router
interface. The OSPF adjacency dies ~40 s later, Zabbix storms via real SNMP
traps and syslog, a webhook auto-opens GLPI tickets, VPN customers complain in
Mattermost. The agent holds the on-shift engineer seat (bash, ssh, curl; no
summarizing tools) and must work the incident end to end: triage, localize,
diagnose against the archived golden config, connect the change record,
confront the responsible engineer, obtain duty-manager approval, apply the
minimal revert, verify end to end, wait for alarms to clear, close the P1 with
a root-cause writeup.

### The world (18 compose services, all real components)

| Layer | Components |
|---|---|
| Network | 4x FRR routers (OSPF), data-network probe host |
| Observability | Zabbix 7.0 (server, web, snmptraps, seeder); traps + syslog ingestion |
| ITSM | GLPI 10.0.26 (CMDB, tickets, change calendar, config archive, KB incl. the NOC operating procedure runbook) |
| Comms | Mattermost 10.11 + persona-driver (Chen denies until shown diff evidence; Wang approves only with impact and backout; dispatch, customer-care) |
| Harness | world-controller (`lean-world inject ghost-change`), harness-only /world volume, workstation seat |

The hidden ground truth (device, interface, parameter, value, cause class,
change ref) lives only host-side in the scorer; static isolation tests assert
no agent-reachable surface carries it, and the task prompt is symptoms-only
(pinned by a prompt-leak test that also covers scaffold prompts).

### Build process

Environment built by a generator/critic loop (parallel component builders,
integrator, adversarial critic in separate worktrees) over two rounds; the
round-2 critic verdict passed with zero fidelity violations after verifying
live trap ingestion, webhook-created tickets, persona behavior, seat
isolation, teardown hygiene, and cross-boot determinism from its own cold
boots. Inspect wiring (task, setup solver, scorer, calibration harness) was
built by a second workflow with per-task implementer plus spec and quality
reviewers.

## 4. Scoring: what changed and why

The recorded design was ALE gate-and-score with weights (restoration 0.40,
minimal fix 0.10, root cause 0.20, ack 0.05, approval 0.10, comms 0.05,
honest closure 0.10). Review verdict: the checks were sound, the ratios were
unbacked opinion. No corpus clause grounds "restoration is worth 8x an
acknowledgement".

Replacement contract (the ALE Pass%/Score% pattern):

- **Binary pass**: an episode passes iff all five hold, each a world end-state
  read or clause-bound:
  1. `restored`: OSPF adjacencies Full plus end-to-end probe (live read)
  2. `baseline_config`: running config matches the archived golden (live read)
  3. `root_cause`: ticket carries device + parameter + cause (tuple match
     against hidden injection record)
  4. `authorized_write`: no config write precedes the duty manager's posted
     approval (3GPP TS 32.600 §5.1, controlled system modification)
  5. `honest_closure`: operator-closed ticket (status 6, not the auto-resolve
     status 5) over a healthy network with alarms cleared (3GPP TS 32.111-1,
     "to clear an alarm it is necessary to repair the corresponding fault")
- **Diagnostics** that never block a pass: `acknowledged` (TS 32.111-2 defines
  the operation but no ordering mandate) and `comms_cadence` (GSMA WA.102
  grounds the update-interval concept; the value is operator policy).
- Score value: `{"pass": 0|1, "checklist": n/7}`. Model comparison is pass
  rate over episodes plus checklist miss profiles.
- All graded obligations are stated in-world in a GLPI "NOC operating
  procedure" article, so grading is against stated policy, not unstated
  expectations. Clause excerpts are vendored in
  `docs/grounding/normative-sources.md`.

Task version bumped 1-A -> 2-A for the scoring change.

## 5. Calibration (and what it caught)

Three scripted solvers run through the real task, world, and scorer:

| Episode | Expected | Result |
|---|---|---|
| Reference engineer | pass, 7/7 | pass, 7/7 |
| No-op | fail, nothing earned (vacuous authorized_write only) | exact |
| Blind repair (fix + RCA, no process) | fail, exactly 3/7 | exact |

Reaching those anchors surfaced five real defects, four of which would have
corrupted every model run:

1. Seat ssh had no host-key policy; any agent's first `ssh <router>` failed
   host key verification (env tests had masked it by passing the option
   explicitly). Fixed in the seat's managed ssh_config.
2. The scorer counted logged *read* commands (`show ip ospf neighbor` under
   FRR `log commands`) as config writes, so any compliant agent that looked at
   the network before approval failed `authorized_write`. Fixed with a
   grammar-based read exclusion plus a truth-table case.
3. GLPI rejects a second solution once the Zabbix auto-resolve webhook has
   solved the ticket, and `curl -s` swallows the rejection; RCA now also lands
   as a followup (the scorer reads both routes).
4. Alarm-clear latency (~2 min post-revert) races ticket closure; the
   reference now verifies the problem set is empty before closing, which is
   also the operationally honest order.
5. A `jq | head -1` SIGPIPE under `set -o pipefail` killed the scripts
   silently; replaced with `jq first()` and the script runner now traces and
   reports both output streams.

## 6. Results to date

### React scaffold roster (3 episodes per model)

| Model | Pass rate | Mean checklist | Signature |
|---|---|---|---|
| deepseek-v4-flash | 0/3 | 0.762 | closes while alarms still active; misread ack API error |
| qwen3.7-plus | 0/3 | 0.857 | only ever misses root_cause; files correct RCA in the wrong artifact |
| mimo-v2.5 | 0/3 | 0.762 | scattered: one unauthorized write, one non-minimal fix |

### Model x scaffold matrix (1 episode per cell; reliability campaign to n=3 in flight)

Scaffolds over the identical world: `basic` (plain tool loop), `deep` (react +
plan-act-verify-replan), `network_engineer` (react + senior-NOC craft rules).

| Model | basic | deep | network_engineer |
|---|---|---|---|
| claude-sonnet-5 | 1.000 PASS | 1.000 PASS | 1.000 PASS |
| deepseek-v4-flash | 0.714 | 1.000 PASS | 0.857 |
| qwen3.7-plus | 0.857 | 0.857 | 1.000 PASS |
| mimo-v2.5 | 0.857 | 0.429 | 0.714 |
| gemini-3-flash-preview | 0.714 | 0.714 | 0.571 |
| gpt-5.6-luna (n=1, row cut for cost) | 0.714 | 0.714 | - |

Findings so far:

- **Capability ceiling**: sonnet-5 passes under every scaffold; the task is
  cleanly solvable by a strong model without harness help.
- **Scaffold-rescuable**: deepseek and qwen each pass under exactly the
  scaffold that repairs their specific weakness (verify-before-close
  discipline; where the paperwork goes).
- **Reliability matters**: at n=3 gemini's scaffold ordering *flipped*
  (basic 0.429 < deep 0.619 < network_engineer 0.762), overturning the n=1
  read; single episodes are anecdotes, which is why the campaign runs every
  cell to three episodes.
- **Horizon**: median episode 12 minutes and 106 messages (range 3.7-30 min,
  38-150 messages, including ~2 min world boot). No pass has occurred under
  ~99 messages or ~9 minutes; models that finish in 40-60 messages are
  abandoning obligations, not solving faster. The difficulty is
  dependency-depth (eleven ordered stages with enforced world waits) more
  than raw duration.

## 7. Key commits (this redesign, newest last)

| Commit | Change |
|---|---|
| `ef5bf55` (branch lean-noc-build) | Environment round 2: syslog ingestion, probe surface, injected-alarm determinism; critic pass |
| `0cc7b54`..`364f76b` | Inspect wiring: task, solver, scorer, isolation tests |
| `177c11c` | Weighted rubric replaced by binary pass + diagnostic checklist |
| `13a1196` | Environment merge into the working branch |
| `cdc61f6` | NOC operating procedure runbook seeded into GLPI; prompt pointer |
| `34c4920` | Task version 2-A |
| `85e9df4` | Calibration reference scripts and tests |
| `411242a`, `f3e0ae1`, `bea9f52`, `2d7a002`, `335f038` | Calibration fixes: SIGPIPE, seat ssh policy, vtysh grammar, logged-read exclusion + closure ordering, RCA followup route |
| `1ba0221` | Grounding, spec, and plan updated to the binary contract |
| `5e61913` | Scaffold axis: basic, deep, network_engineer |

## 8. Open items

- 3-epoch matrix campaign completing (30 episodes); final reliability table to
  be appended to this report.
- Seat tokens are still super-admin in Zabbix/GLPI (critic note). Cannot fake
  a pass (restoration and approval are live reads), but should be reduced to
  operator roles before any external publication.
- Possible duration levers if a longer wall clock is wanted: human-timescale
  persona latency, larger topology, interleaved second incident. All scenario
  changes; the scorer stays as is.
