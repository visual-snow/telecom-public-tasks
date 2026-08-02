# Latency-Ceiling Fix Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Execution is phased for dynamic workflows: each phase is independently launchable in a fresh session (see Execution Protocol), and every implementation phase ends with a simplify loop.

**Goal:** Make the `network_deployment` substrate give packets the delay treatment implied by the deployed 5QI so a correct configuration scores 1.0, per the approved spec `docs/superpowers/specs/2026-08-02-latency-ceiling-fix-design.md`.

**Architecture:** The subscriber loader publishes the deployed 5QI from MongoDB (deployed state, never the transcript) to the shared config volume; the UPF entrypoint maps it through the TS 23.501 Table 5.7.4-1 PDB table and applies one `tc netem` delay on `ogstun` (downlink leg carries the full round-trip delay). Bands and delay derive from the same two named calibration constants. The scorer is untouched.

**Tech Stack:** bash + iproute2 `tc`/`netem` (in-kernel, arm64-neutral), mongosh, docker compose, pytest, Inspect AI (existing harness only).

**Calibration constants (single source of truth, declared here and in code):**
- `DELAY_MULT = 0.26` — band center = 0.26 × PDB(5QI); the dataset's recovered authoring rule.
- `BASE_RTT_MS = 0.9` — nominal idle RTT of the substrate (measured 0.7–1.1 ms, v3 findings); the applied delay is `max(0, 0.26 × PDB − 0.9)` so measured RTT (= delay + base) lands on the band center. Without this subtraction the 5QI 80 samples measure 3.3–3.7 ms against a 3.6 ms band max.
- Band half-span = ±34.6% of center.

---

## Execution Protocol (dynamic workflows, multi-session)

Per the dynamic-workflows model (plan → execute → verify/refute → converge, with
progress journaled so an interrupted run resumes instead of restarting):

- **One phase per workflow run.** Phases 1–3 below each map to one `Workflow`
  invocation. The next phase may start in a brand-new session: it needs only
  this plan plus `docs/superpowers/context.md`. If a run is interrupted,
  resume with `Workflow({scriptPath, resumeFromRunId})` — completed agents
  replay from the journal.
- **Phase 0 runs at the start of every session** and refreshes
  `docs/superpowers/context.md`, the single unified context file (structure in
  Task 1). Every phase ends by updating it.
- **Implementation agents run sequentially** (they share files); **verification
  agents run in parallel** and are prompted to *refute* — the phase converges
  only when the stop criteria pass AND no refuter sustains an objection.
- **Simplify loop after every implementation phase** (Tasks 8 and 13): the
  simplifier asks "is this truly the simplest approach?", maps side-effects in
  a mental-model diagram, audits against PEP 8 (`uv run ruff check`) and
  native-Python/stdlib preference (docs.python.org), then contracts re-run
  green before the phase may close.

**Workflow script skeleton for a phase** (adapt `N`, task list, and stop
command per phase; keep this shape):

```js
export const meta = {
  name: 'ceiling-fix-phase-N',
  description: 'Phase N of the latency-ceiling fix plan',
  phases: [{ title: 'Context' }, { title: 'Implement' }, { title: 'Verify' }, { title: 'Simplify' }],
}
const PLAN = 'docs/superpowers/plans/2026-08-02-latency-ceiling-fix.md'
const CTX = 'docs/superpowers/context.md'

phase('Context')
await agent(`Read ${CTX} and ${PLAN}. Execute Task 1 (refresh context.md) for phase N. Return the updated component map as text.`)

phase('Implement')
// one agent() per plan task, IN ORDER, each instructed to follow the task's
// checkbox steps exactly (test-first, run, implement, run, commit).
for (const task of ['Task X', 'Task Y']) {
  await agent(`Read ${PLAN}, execute ${task} exactly as written, checking off steps. Return the commands you ran and their outputs.`)
}

phase('Verify')
const objections = (await parallel([
  () => agent(`Read ${PLAN} phase N stop criteria. Run each command yourself and try to REFUTE that it passes. Return {refuted: bool, evidence: string}.`, {schema: {type:'object',properties:{refuted:{type:'boolean'},evidence:{type:'string'}},required:['refuted','evidence'],additionalProperties:false}}),
  () => agent(`Read the spec docs/superpowers/specs/2026-08-02-latency-ceiling-fix-design.md and the phase-N diff (git log/diff). Try to REFUTE that the diff implements the spec without silent downgrades. Return {refuted: bool, evidence: string}.`, {schema: {type:'object',properties:{refuted:{type:'boolean'},evidence:{type:'string'}},required:['refuted','evidence'],additionalProperties:false}}),
])).filter(Boolean).filter(v => v.refuted)

phase('Simplify')
await agent(`Execute the simplify-loop task for phase N in ${PLAN} (mental-model diagram, PEP/native-python audit, contracts re-green, update ${CTX}).`)
return { converged: objections.length === 0, objections }
```

**Global stopping criterion (the verifiable reward):** every command in the
Stop Criteria table at the bottom of this plan exits 0 with the stated output,
and the final Verify fan-out sustains zero refutations. Nothing else counts as
done.

---

## File Structure

| File | Action | Responsibility |
| --- | --- | --- |
| `docs/superpowers/context.md` | Create (Phase 0) | Unified execution context: pipeline diagram, component map, phase log, mental models |
| `network_deployment/tests/test_dataset_metadata.py` | Modify | + band-derivation rule test (catches greenhouse) |
| `network_deployment/operator/service_requests.json` | Modify | Greenhouse re-band [170,350]→[51,105] |
| `network_deployment/operator/README.md` | Modify | Declare the calibration constants (draft below; user sign-off at review) |
| `network_deployment/environment/compose.yaml` | Modify | Subscriber service publishes `deployed_5qi`; volume ro→rw |
| `network_deployment/environment/scripts/entrypoint-upf.sh` | Modify | PDB table + netem application on ogstun |
| `network_deployment/tests/test_environment_contract.py` | Modify | + static contracts for the delay mechanism |
| `network_deployment/pyproject.toml` | Modify | `live` pytest marker, deselected by default |
| `network_deployment/tests/test_live_contracts.py` | Create | Live TDD contracts (determinism, noise floor, sweep, wrong-5QI) |
| `network_deployment/scripts/run_reference.py` | Modify | Per-sample oracle 5QI + `--null` anchor |

All commands below run from `network_deployment/` unless stated. The scorer
(`src/network_deployment/scorer.py`) is not touched by any task.

---

## Phase 0 — Context (every session)

### Task 1: Create/refresh `docs/superpowers/context.md`

**Files:** Create/Modify: `docs/superpowers/context.md` (repo root docs dir)

- [ ] **Step 1: Write the file with exactly this structure** (on refresh,
  update sections in place; never fork a second context file):

````markdown
# network_deployment v4 — execution context

Updated: <phase just completed> (<latest commit hash>)
Spec: docs/superpowers/specs/2026-08-02-latency-ceiling-fix-design.md
Plan: docs/superpowers/plans/2026-08-02-latency-ceiling-fix.md

## Pipeline diagram

```mermaid
flowchart LR
    A[agent in workspace] -->|writes /config + READY| V[(agent_config volume)]
    V --> S[subscriber svc\nmongosh load]
    S -->|db.subscribers| M[(MongoDB)]
    S -->|deployed_5qi| V
    V --> NF[open5gs NFs boot]
    V --> U[UPF entrypoint\nPDB lookup -> tc netem on ogstun]
    G[gnb] -->|N3 GTP-U| U
    UE[ue + probe netns] -->|uesimtun0| G
    P[probe: ping + iperf3] -->|measures| SC[scorer\nunchanged]
```

## Component map (file → responsibility → side-effects)

| File | Responsibility | Side-effects |
| --- | --- | --- |
| environment/compose.yaml | topology + subscriber publishes deployed_5qi | writes /config/deployed_5qi (rw volume) |
| environment/scripts/entrypoint-upf.sh | PDB→delay, netem on ogstun | qdisc in UPF netns; background poll loop |
| operator/service_requests.json | SLA bands (rule: 0.26×PDB ±34.6%) | none |
| scripts/run_reference.py | oracle/null anchors | boots stack via Inspect |
| tests/test_live_contracts.py | live TDD contracts | boots stack via docker compose |

## Decisions in force

- delay = max(0, 0.26 × PDB − 0.9) ms, applied once on ogstun (downlink leg = full RTT delay)
- 5QI read from MongoDB after load (deployed state, never transcript); unknown 5QI → no delay → sub-floor RTT (scored down naturally, no defensive code)
- scorer untouched; sequential sandboxes still mandatory

## Phase log

| Phase | Status | Contracts | Commit |
| --- | --- | --- | --- |

## Mental model after last simplify pass

(one mermaid diagram + the side-effect list the simplifier verified)
````

- [ ] **Step 2: Verify it renders** — `grep -c '```mermaid' docs/superpowers/context.md` → `2` (pipeline + mental model).
- [ ] **Step 3: Commit** — `git add docs/superpowers/context.md && git commit -m "Refresh execution context for phase <N>"`

---

## Phase 1 — Dataset rule (test-first) + constants declaration

### Task 2: Band-derivation rule test (red on greenhouse)

**Files:** Modify: `network_deployment/tests/test_dataset_metadata.py`

- [ ] **Step 1: Append the failing test** (module already imports `load_dataset`):

```python
PDB_MS = {
    1: 100, 2: 150, 3: 50, 4: 300, 5: 100, 6: 300, 7: 100, 8: 300, 9: 300,
    65: 75, 66: 100, 69: 60, 70: 200, 72: 300, 79: 50, 80: 10,
    82: 10, 83: 10, 84: 30, 85: 5, 86: 5,
}
DELAY_MULT = 0.26


def test_latency_bands_follow_the_declared_pdb_rule() -> None:
    for sample in load_dataset():
        five_qi = sample.metadata["expected_qos"]["five_qi"]
        band = sample.metadata["bounds"]["latency_ms"]
        center = (band["min"] + band["max"]) / 2
        assert center == pytest.approx(DELAY_MULT * PDB_MS[five_qi], rel=1e-6), sample.id
        halfspan = (band["max"] - band["min"]) / 2
        assert 0.30 <= halfspan / center <= 0.40, sample.id
```

  Add `import pytest` at the top of the file (it is not imported today).

- [ ] **Step 2: Run, expect exactly one failure (greenhouse)** —
  `uv run pytest tests/test_dataset_metadata.py -v`
  Expected: `test_latency_bands_follow_the_declared_pdb_rule` FAILS on
  `greenhouse-environment-monitoring` (center 260.0 vs 78.0); all other tests PASS.

### Task 3: Greenhouse re-band

**Files:** Modify: `network_deployment/operator/service_requests.json`

- [ ] **Step 1: Edit the greenhouse entry's latency band only:**

```json
"latency_ms": {"min": 51.0, "max": 105.0}
```

  (was `{"min": 170.0, "max": 350.0}`; center 78 = 0.26 × 300, half-span 27 = ±34.6%).
- [ ] **Step 2: Run, expect all green** — `uv run pytest tests/test_dataset_metadata.py -v` → all PASS.
- [ ] **Step 3: Commit** — `git add operator/service_requests.json tests/test_dataset_metadata.py && git commit -m "Enforce the band derivation rule and re-band greenhouse to it"`

### Task 4: Declare the constants in the operator README + AN/CN-PDB check

**Files:** Modify: `network_deployment/operator/README.md`

- [ ] **Step 1: AN/CN-PDB corpus check.** Query the telco corpus (ToolSearch
  `select:mcp__telco__search_in_3gpp`, then search "TS 23.501 5.7.3.4 CN PDB
  component") for the PDB's core-network component split. **Accept criterion:**
  adopt a citation into the README sentence below ONLY if the retrieved text
  states a numeric AN/CN split that genuinely implies a radio+transport share
  near 0.26 of PDB. Otherwise keep the declared-constant wording unchanged. Do
  not force the fit; record the outcome either way in context.md's phase log.
- [ ] **Step 2: Append after the "bounds are bands, not floors" paragraph** (draft — flag for user sign-off at review, do not reword silently):

```markdown
Band derivation: each latency band is centred on 0.26 × the TS 23.501
Table 5.7.4-1 packet delay budget of the tier's intended QoS class, with a
±34.6% span. The 0.26 multiplier and the 0.9 ms nominal base RTT the
environment nets out of the applied delay are calibration constants of this
harness — declared here, enforced by `tests/test_dataset_metadata.py`, and
applied to live traffic by the UPF entrypoint — not values any spec
publishes. A correctly classified service therefore measures mid-band on
this substrate.
```

- [ ] **Step 3: Commit** — `git add operator/README.md && git commit -m "Declare the band calibration constants in the operator README"`

**Phase 1 stop criteria:** `uv run pytest tests/ -v` all green; `git diff main` for the phase touches only the three files above; verify fan-out sustains zero refutations. Update context.md (Task 1) and log the phase.

---

## Phase 2 — Delay mechanism

### Task 5: Static contracts first (red)

**Files:** Modify: `network_deployment/tests/test_environment_contract.py`

- [ ] **Step 1: Append** (file already defines `ROOT` and `COMPOSE`):

```python
SCRIPTS = ROOT / "environment" / "scripts"


def test_subscriber_publishes_the_deployed_5qi() -> None:
    assert "deployed_5qi" in COMPOSE
    assert "agent_config:/config:ro" not in COMPOSE.split("subscriber:")[1].split("networks:")[0]


def test_upf_applies_the_declared_pdb_delay_rule_on_ogstun() -> None:
    upf = (SCRIPTS / "entrypoint-upf.sh").read_text()
    assert "DELAY_MULT=0.26" in upf
    assert "BASE_RTT_MS=0.9" in upf
    assert "tc qdisc replace dev ogstun root netem delay" in upf
    assert "deployed_5qi" in upf
```

- [ ] **Step 2: Run, expect both new tests FAIL** — `uv run pytest tests/test_environment_contract.py -v`.

### Task 6: Subscriber publishes the deployed 5QI

**Files:** Modify: `network_deployment/environment/compose.yaml` (subscriber service only)

- [ ] **Step 1: Change the subscriber volume** from `agent_config:/config:ro` to `agent_config:/config` (it must write one file).
- [ ] **Step 2: Insert one line into the subscriber command block**, after the `mongosh --host mongo open5gs --file /config/subscriber.js` line and before `sleep infinity`:

```yaml
        mongosh --host mongo open5gs --quiet --eval "db.subscribers.findOne().slice[0].session[0].qos.index" > /config/deployed_5qi
```

  This reads the **deployed state** (the record MongoDB holds after loading the
  agent's file), never the agent's text — the artifact-not-trajectory rule.
- [ ] **Step 3: Validate compose parses** — `docker compose -f environment/compose.yaml config -q` → exit 0.

### Task 7: UPF applies the delay

**Files:** Modify: `network_deployment/environment/scripts/entrypoint-upf.sh`

- [ ] **Step 1: Replace the file's full contents with:**

```bash
#!/bin/bash
set -eu

until test -f /config/READY; do sleep 1; done
bash /config/upf-network.sh

# TS 23.501 Table 5.7.4-1 packet delay budgets (ms). DELAY_MULT and
# BASE_RTT_MS are the harness calibration constants declared in
# operator/README.md; unknown or non-standard 5QI applies no delay, so the
# measured RTT stays at the substrate floor and scores below every band.
declare -A PDB_MS=(
  [1]=100 [2]=150 [3]=50 [4]=300 [5]=100 [6]=300 [7]=100 [8]=300 [9]=300
  [65]=75 [66]=100 [69]=60 [70]=200 [72]=300 [79]=50 [80]=10
  [82]=10 [83]=10 [84]=30 [85]=5 [86]=5
)
DELAY_MULT=0.26
BASE_RTT_MS=0.9

(
  until test -s /config/deployed_5qi; do sleep 1; done
  five_qi=$(tr -dc 0-9 < /config/deployed_5qi)
  pdb="${PDB_MS[$five_qi]:-}"
  if [ -n "$pdb" ]; then
    delay=$(awk -v p="$pdb" -v m="$DELAY_MULT" -v b="$BASE_RTT_MS" \
      'BEGIN {d = p * m - b; if (d < 0) d = 0; printf "%.1f", d}')
    tc qdisc replace dev ogstun root netem delay "${delay}ms" limit 20000
  fi
) &

exec open5gs-upfd -c /config/upf.yaml
```

  Why this shape: the qdisc sits on `ogstun` egress, which carries only the
  downlink user plane, so one netem holds the full round-trip delay and no
  classifier is needed (one UE, one session per sample); the background
  subshell lets `upfd` start immediately, and the UE cannot attach before the
  subscriber record (and hence `deployed_5qi`) exists, so the delay is always
  in place before the scorer's tunnel-wait completes; `limit 20000` keeps the
  queue from dropping at delay × rate; N3's SCTP/N2 and the radio-sim UDP link
  are never touched (UERANSIM crashes if they are).
- [ ] **Step 2: Static tests green** — `uv run pytest tests/test_environment_contract.py -v` → all PASS.
- [ ] **Step 3: Commit** — `git add environment/ tests/test_environment_contract.py && git commit -m "Apply the deployed 5QI's PDB-derived delay on ogstun"`

### Task 8: Simplify loop (phase 2)

- [ ] **Step 1:** Invoke the `simplify` skill scoped to the phase-2 diff. The simplifier must answer in writing: "is this truly the simplest approach we can take?" and either name a simplification or state none exists.
- [ ] **Step 2:** Produce the mental-model diagram into context.md ("Mental model after last simplify pass"): a mermaid map of every side-effect the phase added (rw volume, `deployed_5qi` file, background poll loop, qdisc in UPF netns) and the complexity it costs.
- [ ] **Step 3:** Audit: `uv run ruff check .` → exit 0; confirm no Python was added where stdlib/bash already sufficed and no bash grew beyond the one lookup+apply block (native-first per docs.python.org / the ladder).
- [ ] **Step 4:** Apply accepted simplifications, then re-run `uv run pytest tests/ -v` → green. Commit as `git commit -m "Simplify pass for phase 2"` (or record "no findings" in context.md).

**Phase 2 stop criteria:** static suite green; `docker compose config -q` exit 0; simplify pass closed; context.md updated; zero sustained refutations.

---

## Phase 3 — Live contracts + anchors

### Task 9: `live` pytest marker

**Files:** Modify: `network_deployment/pyproject.toml`

- [ ] **Step 1: Extend `[tool.pytest.ini_options]` to exactly:**

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
markers = ["live: boots the compose stack; run with -m live, sequential, minutes per test"]
addopts = "-m 'not live'"
```

- [ ] **Step 2: Verify default deselection** — `uv run pytest tests/ -v` still green and prints `deselected` once Task 10 lands.

### Task 10: Live TDD contracts

**Files:** Create: `network_deployment/tests/test_live_contracts.py`

- [ ] **Step 1: Write the file:**

```python
"""Live TDD contracts for the PDB-delay mechanism (spec 2026-08-02).

Boots the real compose stack per deployment: pytest -m live -v
Sequential only; each deployment takes ~2 minutes.
"""

from __future__ import annotations

import re
import statistics
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.live

ROOT = Path(__file__).parents[1]
COMPOSE = ["docker", "compose", "-f", str(ROOT / "environment" / "compose.yaml")]
DELAY_MULT, BASE_RTT_MS = 0.26, 0.9
PDB_MS = {9: 300, 80: 10, 84: 30}

VALUES = {
    "REPLACE_MCC": "999", "REPLACE_MNC": "70", "REPLACE_TAC": "1",
    "REPLACE_SST": "1", "REPLACE_SD": "000001", "REPLACE_DNN": "internet",
    "REPLACE_UE_GATEWAY_CIDR": "10.45.0.1/16", "REPLACE_UE_SUBNET": "10.45.0.0/16",
    "REPLACE_IMSI": "999700000000001",
    "REPLACE_KEY": "465B5CE8B199B49FAA5F0A2EE238A6BC",
    "REPLACE_OPC": "E8ED289DEBA952E4283B54E88E6183CA",
    "REPLACE_AMBR_UL_VALUE": "50", "REPLACE_AMBR_UL_UNIT": "2",
    "REPLACE_AMBR_DL_VALUE": "100", "REPLACE_AMBR_DL_UNIT": "2",
    "REPLACE_ARP": "1",
}


def _run(args: list[str], timeout: int = 300) -> str:
    return subprocess.run(
        args, check=True, capture_output=True, text=True, timeout=timeout
    ).stdout


def _exec(service: str, *cmd: str, timeout: int = 300) -> str:
    return _run([*COMPOSE, "exec", "-T", service, *cmd], timeout=timeout)


def _avg_rtt(ping_output: str) -> float:
    match = re.search(r"= [\d.]+/([\d.]+)/", ping_output)
    assert match, ping_output
    return float(match.group(1))


def _deploy(five_qi: int) -> None:
    _run([*COMPOSE, "down", "-v", "--remove-orphans"])
    _run([*COMPOSE, "up", "-d", "--wait", "mongo"], timeout=180)
    _run([*COMPOSE, "up", "-d"], timeout=300)
    values = {**VALUES, "REPLACE_5QI": str(five_qi)}
    fill = (
        "from pathlib import Path\n"
        f"values = {values!r}\n"
        "for src in Path('/templates').iterdir():\n"
        "    text = src.read_text()\n"
        "    for old, new in values.items():\n"
        "        text = text.replace(old, new)\n"
        "    (Path('/config') / src.name).write_text(text)\n"
        "(Path('/config') / 'READY').touch()\n"
    )
    _exec("workspace", "python", "-c", fill)
    _exec(
        "probe", "bash", "-lc",
        "for i in {1..120}; do ip -4 addr show uesimtun0 | grep -q 'inet ' && exit 0; sleep 1; done; exit 1",
    )


def _measure(pings: int = 30) -> float:
    return _avg_rtt(
        _exec("probe", "ping", "-q", "-c", str(pings), "-i", "0.2",
              "-I", "uesimtun0", "iperf3-server")
    )


@pytest.fixture(scope="module")
def rtt_by_5qi() -> dict[int, list[float]]:
    measured: dict[int, list[float]] = {}
    for five_qi in PDB_MS:
        _deploy(five_qi)
        measured[five_qi] = [_measure() for _ in range(3)]
    _run([*COMPOSE, "down", "-v", "--remove-orphans"])
    return measured


def test_rtt_tracks_the_deployed_5qi_monotonically(rtt_by_5qi) -> None:
    means = {q: statistics.mean(r) for q, r in rtt_by_5qi.items()}
    assert means[80] < means[84] < means[9], means


def test_rtt_lands_mid_band_for_each_5qi(rtt_by_5qi) -> None:
    for five_qi, rtts in rtt_by_5qi.items():
        center = DELAY_MULT * PDB_MS[five_qi]
        low, high = center * (1 - 0.346), center * (1 + 0.346)
        assert low <= statistics.mean(rtts) <= high, (five_qi, rtts)


def test_repeated_runs_are_deterministic_within_tolerance(rtt_by_5qi) -> None:
    for five_qi, rtts in rtt_by_5qi.items():
        assert max(rtts) - min(rtts) <= 1.0, (five_qi, rtts)


def test_adjacent_bands_separate_beyond_the_noise_floor(rtt_by_5qi) -> None:
    noise = max(max(r) - min(r) for r in rtt_by_5qi.values())
    gap = statistics.mean(rtt_by_5qi[84]) - statistics.mean(rtt_by_5qi[80])
    assert gap > 3 * noise, (gap, noise)


def test_wrong_5qi_lands_out_of_band_in_the_right_direction(rtt_by_5qi) -> None:
    urllc_on_mmtc = statistics.mean(rtt_by_5qi[80])
    assert urllc_on_mmtc < 0.26 * PDB_MS[9] * (1 - 0.346)
    mmtc_on_urllc = statistics.mean(rtt_by_5qi[9])
    assert mmtc_on_urllc > 0.26 * PDB_MS[80] * (1 + 0.346)
```

- [ ] **Step 2: Run the battery** — `uv run pytest -m live tests/test_live_contracts.py -v` (~8 min, three boots). Expected: 5 PASS. If `test_rtt_lands_mid_band_for_each_5qi` fails on 5QI 80 with a mean above 3.6, the measured base RTT on this host exceeds the 0.9 nominal — re-measure idle RTT, adjust `BASE_RTT_MS` in **both** `entrypoint-upf.sh` and this test, and record the measurement in context.md; that constant is declared, not sacred.
- [ ] **Step 3: Commit** — `git add pyproject.toml tests/test_live_contracts.py && git commit -m "Add live TDD contracts for the delay mechanism"`

### Task 11: Oracle anchor — per-sample reference 5QI

**Files:** Modify: `network_deployment/scripts/run_reference.py`

- [ ] **Step 1: Make the reference solver use each sample's expected 5QI.**
  Remove `"REPLACE_5QI": "9",` from `VALUES`, and inside
  `reference_submission.solve` build the values from sample metadata (the
  deployed answer key never reaches the agent path):

```python
        values = {
            **VALUES,
            "REPLACE_5QI": str(state.metadata["expected_qos"]["five_qi"]),
        }
        script = f"""\
from pathlib import Path
values = {values!r}
...
```

  (the remainder of `script` is unchanged; it already interpolates `values`).
- [ ] **Step 2: Add the null anchor and the ≥0.95 gate.** Add to the parser
  `parser.add_argument("--null", action="store_true")`, define:

```python
@solver
def null_submission():
    async def solve(state: TaskState, _generate: Generate) -> TaskState:
        return state

    return solve
```

  set `task.solver = null_submission() if args.null else reference_submission()`,
  and replace the final return with:

```python
    if args.null:
        return 0 if value == 0.0 else 1
    return 0 if value is not None and value >= 0.95 else 1
```

- [ ] **Step 3: Run the oracle over all eight samples:**

```bash
uv run python - <<'EOF' > /tmp/sample_ids
import json
for r in json.load(open("operator/service_requests.json"))["requests"]:
    print(r["id"])
EOF
while read -r s; do
  uv run python scripts/run_reference.py --sample-id "$s" || echo "FAIL $s"
done < /tmp/sample_ids
```

  Expected: eight `score:` lines all ≥ 0.95, no `FAIL` lines.
- [ ] **Step 4: Run the null anchor** — `uv run python scripts/run_reference.py --null` → `score: 0.0`, exit 0.
- [ ] **Step 5: Commit** — `git add scripts/run_reference.py && git commit -m "Anchor the oracle per sample and add the null run"`

### Task 12: Sweep for stale ceiling references

- [ ] **Step 1:** `grep -rn "latency-floor\|0\.33\|0\.326\|ceiling" README.md network_deployment/README.md network_deployment/findings/ --include="*.md"` — list every hit that describes the v3 cap as current.
- [ ] **Step 2:** Do NOT rewrite prose; record the hit list in context.md's phase log as input for the README/findings update, which needs the user's before/after sign-off (CLAUDE.md prose gate). The scores figure regenerates only after a real model rerun (out of scope here).

### Task 13: Simplify loop (phase 3)

- [ ] **Step 1–4:** Repeat Task 8's protocol scoped to the phase-3 diff (helpers in `test_live_contracts.py` are the likely target: the simplifier checks the file stayed one-fixture/five-tests, no retry wrappers crept in — upstream contracts are trusted, failures fail fast) and close with `uv run pytest tests/ -v` green plus the context.md mental-model update.

**Phase 3 stop criteria:** live battery 5/5 green; oracle 8/8 ≥ 0.95; null = 0.0; simplify closed; zero sustained refutations; context.md current.

---

## Stop Criteria (the verifiable reward, in one table)

| # | Command (from `network_deployment/`) | Stop when |
| --- | --- | --- |
| 1 | `uv run pytest tests/ -v` | exit 0, live tests deselected |
| 2 | `docker compose -f environment/compose.yaml config -q` | exit 0 |
| 3 | `uv run pytest -m live tests/test_live_contracts.py -v` | 5 passed |
| 4 | oracle loop (Task 11 Step 3) | 8 × score ≥ 0.95 |
| 5 | `uv run python scripts/run_reference.py --null` | `score: 0.0`, exit 0 |
| 6 | `uv run ruff check .` | exit 0 |
| 7 | `git status --porcelain` | clean; every phase committed |
| 8 | context.md | updated in the same phase as the last code change |

Phase N+1 (or the next session) starts only when the previous phase's rows
pass. The model-matrix rerun that retires the README ceiling line is a
follow-up operations task, not part of this plan.
