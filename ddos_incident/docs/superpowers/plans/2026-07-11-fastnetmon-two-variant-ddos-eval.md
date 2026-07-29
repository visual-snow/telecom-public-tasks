# FastNetMon Two-Variant DDoS Eval Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make DDoS detection real (FastNetMon) and split the eval into two task
variants over one stack: Variant A (agent reacts to a live attack FastNetMon
pages it about) and Variant B (agent builds an unattended auto-defense, graded on
held-out attacks proven to break the bare env).

**Architecture:** Shared arm64 recipe stack (`ddos_flow_mitigation_sandbox`) gains
a real FastNetMon service. The eval (`ddos-attack-eval`) strips the five read
wrappers, gives the agent a real bash seat, and selects a variant with a
`mode: react | build` task param. Variant A keeps the seeded five-phase director
with an added time-to-mitigate axis; Variant B adds a build-phase solver, a
break-gate that certifies attack potency, held-out attack generation, and a
multiplicative `attacks_stopped x legit_preserved` scorer.

**Tech Stack:** Inspect AI (`inspect_ai`), Docker Compose via OrbStack (arm64),
FastNetMon, GoBGP-to-nftables applier, ntopng, haproxy scrubber, hping3 +
ddosify, pytest, uv. Models via OpenRouter.

**Spec:** `docs/superpowers/specs/2026-07-11-fastnetmon-real-detection-design.md`

---

## Acceptance gate (definition of done)

The build is done only when, from `ddos-attack-eval/`:

```sh
uv run inspect eval ddos_mitigation_bench/ddos_incident -T mode=react  --model openrouter/deepseek/deepseek-v4-flash
uv run inspect eval ddos_mitigation_bench/ddos_incident -T mode=build  --model openrouter/deepseek/deepseek-v4-flash
```

both complete cleanly, and the full matrix runs green (fresh sandbox each, no
timeouts, a real composite in every cell) for:

- scaffolds: `react`, `network_engineer`, `deep`
- models: `openrouter/deepseek/deepseek-v4-flash`,
  `openrouter/minimax/minimax-m3`, `openrouter/qwen/qwen3.7-plus`

plus the oracle gates: Variant A gold=1.0 / noop=0.2 / blackhole=0.0; Variant B
gold=1.0 / noop=0.0 / overblock=0.0; and the break-gate (bare env reds every
graded wave).

---

## File structure

Recipe (`env_recipes_telco/recipes/ddos_flow_mitigation_sandbox/`):
- `src/.../topology/compose.yaml` — add `fastnetmon` service + `alerts` volume.
- `src/.../topology/fastnetmon.Dockerfile` — arm64 FastNetMon image (new).
- `src/.../topology/fastnetmon/fastnetmon.conf` — thresholds, capture, notify (new).
- `src/.../topology/fastnetmon/notify.sh` — ban/unban hook, writes alert JSONL (new).
- `src/.../config.py` — add FastNetMon service name, alert path constants.

Eval (`ddos-attack-eval/src/ddos_mitigation_bench/`):
- `tools.py` — remove the 4 flow-read wrappers (`query_flow_records`, `get_flow_summary`, `list_top_talkers`, `get_realtime_flow_stats`); keep `probe_victim_service` + the `_exec`/`_ntopng_rest_get`/`_capture_ifid` helpers.
- `bgp_tools.py` — `incident_tools()` drops the 4 flow-read wrappers, adds `operator_seat()`; keeps `probe_victim_service`, `list_active_mitigations`, the 6 BGP levers.
- `seat.py` (new) — the operator bash seat tool bound to the `default` service by name.
- `alerts.py` (new) — read helper for the FastNetMon alert JSONL (used by director + oracles, host-side).
- `incident.py` — add per-wave metadata (t_alert hook) for Variant A.
- `director.py` — Variant A: record `t_alert` + `t_green` in each firing phase's snapshot.
- `incident_scorer.py` — Variant A phase score becomes `gate * efficiency`; p1 bound to FastNetMon silence.
- `build_incident.py` (new) — Variant B build-phase solver + grade-phase director.
- `build_scorer.py` (new) — Variant B multiplicative composite.
- `heldout.py` (new) — seeded held-out attack set generator + break-gate helper.
- `gold.py` — add Variant B builder/noop/overblock oracles; keep A oracles.
- `task.py` — add `mode` param routing react vs build.
- `run_incident_matrix.py` — `build_agent()` already selects react(`basic`)/`deepagent`/`network_engineer` (`ne`) via SWEEP_AGENT env; confirm all three survive the new seat+BGP surface and add a `mode` axis. (There is no `agents.py`; scaffolds are `inspect_ai.agent.react`/`deepagent` + the external `network_engineer` package.)

Tests (`ddos-attack-eval/tests/`): one test file per new module plus oracle-gate
and break-gate tests.

---

## Phase 0: De-risk and discovery

No production code. Each task answers a question that later phases depend on and
writes the answer into `docs/superpowers/notes/phase0-findings.md`.

### Task 0.1: Confirm the stack boots and OpenRouter is reachable

**Files:** none (investigation); append findings to `docs/superpowers/notes/phase0-findings.md`.

- [ ] Boot the current recipe stack and confirm health:

```sh
cd env_recipes_telco/recipes/ddos_flow_mitigation_sandbox
docker compose -f src/ddos_flow_mitigation_sandbox/topology/compose.yaml up -d --build
docker compose -f src/ddos_flow_mitigation_sandbox/topology/compose.yaml ps
```
Expected: router, victim, ntopng, redis, attacker, default, scrubber all `healthy`/`running`.

- [ ] Confirm OpenRouter key is present and a model answers:

```sh
cd ../../../ddos-attack-eval
grep -o 'OPENROUTER_API_KEY' .env && echo present || echo MISSING
uv run python -c "import os,openai; print('key len', len(os.environ.get('OPENROUTER_API_KEY','')))"
```
Expected: `present`; nonzero key length. If MISSING, stop and ask the user for the key (only hard blocker that needs the user).

- [ ] Record: boot time, any arm64 warnings, key present y/n.

### Task 0.2: FastNetMon arm64 build spike

**Files:** append to findings; draft `fastnetmon.Dockerfile` candidate.

- [ ] Determine the arm64 install path. Try, in order, until one produces a running `fastnetmon` daemon on `linux/arm64`:
  1. Official install script `curl https://install.fastnetmon.com | bash` on `debian:12`.
  2. Distro package `apt-get install -y fastnetmon` on `debian:12`.
  3. Source build per FastNetMon docs.
- [ ] Verify the daemon starts and reads a pcap interface in a throwaway container:

```sh
docker run --rm --platform linux/arm64 --cap-add NET_RAW --cap-add NET_ADMIN <candidate-image> \
  sh -c 'fastnetmon --version && echo OK'
```
Expected: version prints, `OK`. Record the winning method verbatim as the Dockerfile recipe.

- [ ] Record: FastNetMon config file location, log dir, and the notify_script config key name (`notify_script_path` or the current key), and whether mirror/pcap capture needs `mirror_afpacket` or `interfaces`.

### Task 0.3: Map the real read surfaces the agent will drive

**Files:** append to findings.

- [ ] From the `default` service, confirm the ntopng REST paths the agent will curl:

```sh
docker compose ... exec default sh -c \
 'curl -s http://<ntopng-host>:3000/lua/rest/v2/get/ntopng/interfaces.lua'
```
Record the ifid discovery path and the flow/host/flags REST paths (`get/host/active.lua`, `get/flow/active.lua`, or the version's equivalents). These become the agent-facing examples in the system prompt.

- [ ] Confirm the router counter read and the gobgp CLI read the agent will use in place of `list_active_mitigations`:

```sh
docker compose ... exec router sh -c 'nft list chain ip filter forward'
docker compose ... exec router sh -c 'gobgp global rib -a ipv4-flowspec || gobgp global rib'
```
Record exact command forms that work.

### Task 0.4: Break-gate spike (attack potency on the bare env)

**Files:** append to findings.

- [ ] With FastNetMon absent/unconfigured, fire each candidate attack profile from the attacker at the victim and confirm the probe reds:

```sh
# example: SYN flood
docker compose ... exec attacker sh -c 'hping3 -S --flood -p 80 172.31.20.10 & sleep 20; kill %1'
docker compose ... exec default sh -c 'ddosify -t http://172.31.20.10 -n 50 -d 10 || true'
```
Expected: probe success drops well below 95% during the flood. Record the pps/rate needed to break for each of: UDP amplification, SYN flood, ICMP flood, carpet-bomb /24. A profile that does not break gets its rate raised here.

- [ ] Tear down: `docker compose ... down -v`.

---

## Phase 1: FastNetMon substrate

### Task 1.1: Add the FastNetMon Dockerfile

**Files:**
- Create: `.../topology/fastnetmon.Dockerfile`

- [ ] Write the Dockerfile from the winning Task 0.2 recipe. Skeleton (fill the install line from 0.2):

```dockerfile
FROM debian:12
RUN apt-get update && apt-get install -y curl ca-certificates iproute2 jq \
 && <WINNING_FASTNETMON_INSTALL_FROM_0.2> \
 && apt-get clean
COPY fastnetmon/fastnetmon.conf /etc/fastnetmon.conf
COPY fastnetmon/notify.sh /usr/local/bin/notify.sh
RUN chmod +x /usr/local/bin/notify.sh
CMD ["fastnetmon", "--configuration_file", "/etc/fastnetmon.conf"]
```

- [ ] Build it standalone: `docker build --platform linux/arm64 -f fastnetmon.Dockerfile -t fnm-test .` Expected: success.
- [ ] Commit: `git add ...fastnetmon.Dockerfile && git commit -m "feat(recipe): FastNetMon arm64 image"`

### Task 1.2: FastNetMon config with detect-only default + notify hook

**Files:**
- Create: `.../fastnetmon/fastnetmon.conf`, `.../fastnetmon/notify.sh`

- [ ] Write `fastnetmon.conf`: mirror/pcap capture on the shared victim/router interface (per 0.2), per-host pps/bps thresholds, `notify_script_path=/usr/local/bin/notify.sh`, and BGP/auto-mitigation OFF (the detect-only default; Variant B turns it on by editing this file). Threshold values are placeholders here; Task 1.4 sets them from the measured baseline.
- [ ] Write `notify.sh`: reads FastNetMon's env/argv (client_ip, action ban|unban, pps, bps, flow detail) and appends one JSON line to `/alerts/fastnetmon.jsonl`:

```sh
#!/bin/sh
# FastNetMon calls: notify.sh <client_ip> <data_direction> <pps> <action>
# stdin carries attack details; we capture the summary line.
printf '{"ts":"%s","host":"%s","direction":"%s","pps":"%s","action":"%s"}\n' \
  "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$1" "$2" "$3" "$4" >> /alerts/fastnetmon.jsonl
```
(Adjust arg order to the real FastNetMon calling convention found in 0.2.)

- [ ] Commit.

### Task 1.3: Wire the service + alert volume into compose

**Files:**
- Modify: `.../topology/compose.yaml`
- Modify: `src/ddos_flow_mitigation_sandbox/config.py`

- [ ] Add the `fastnetmon` service: build from `fastnetmon.Dockerfile`, `platform: linux/arm64`, `cap_add: [NET_RAW, NET_ADMIN]`, join the capture netns (`network_mode: "service:victim"` like ntopng, or share the router netns per 0.2), mount `alerts` volume rw at `/alerts`, `depends_on` victim healthy.
- [ ] Mount `alerts` volume ro at `/alerts` on the `default` (seat) service so the agent tails it.
- [ ] Add `alerts:` to the top-level `volumes:` block.
- [ ] Add to `config.py`: `FASTNETMON_SERVICE = "fastnetmon"`, `ALERT_FILE = "/alerts/fastnetmon.jsonl"`.
- [ ] Boot the full stack; confirm all services including `fastnetmon` reach healthy/running.
- [ ] Commit.

### Task 1.4: Threshold from measured baseline (emergent, not invented)

**Files:**
- Modify: `.../fastnetmon/fastnetmon.conf`
- Create: `tests/test_fastnetmon_detection.py`

- [ ] **Write the failing test first.** Boot the stack, run the legit ddosify baseline, assert `/alerts/fastnetmon.jsonl` stays empty (silent on baseline); then run a Task-0.4 attack profile and assert an alert line appears within the window (loud on attack).

```python
# tests/test_fastnetmon_detection.py  (docker suite; skips without LEAN role)
def test_silent_on_baseline_loud_on_attack(stack):
    stack.run_baseline(seconds=20)
    assert stack.alert_lines() == []            # silent on legit
    stack.fire_attack("syn_flood", seconds=20)
    assert any(a["action"] == "ban" for a in stack.alert_lines())  # loud on attack
```

- [ ] Run it, watch it fail (threshold still placeholder; likely fires on baseline or never fires).
- [ ] Measure the baseline per-host pps/bps FastNetMon computes under legit load; set `threshold_pps`/`threshold_bps` above baseline and below the attack rates from 0.4. Record the numbers and their source in the conf as a comment.
- [ ] Run the test until green. Commit.

---

## Phase 2: Variant A (react) with real detection

### Task 2.1: Strip the four flow-read wrappers, add the operator seat

**Files:**
- Modify: `tools.py` (remove `query_flow_records`, `get_flow_summary`, `list_top_talkers`, `get_realtime_flow_stats`; keep `probe_victim_service` and the `_exec`/`_ntopng_rest_get`/`_capture_ifid` helpers used by the probe, gold oracle, and tests)
- Create: `seat.py`
- Modify: `bgp_tools.py` `incident_tools()`
- Modify: `tests/test_agent_surface.py`

- [ ] **Write the failing test:** assert `incident_tools()` no longer contains the four flow-read wrappers, contains `operator_seat`, and still contains `probe_victim_service`, `list_active_mitigations`, and the six BGP levers.
- [ ] Run it, watch it fail.
- [ ] `seat.py`: a custom seat tool that execs on the `default` service by name (there is no x-default, and the seat must be that container specifically):

```python
from inspect_ai.tool import Tool, tool
from inspect_ai.util import sandbox
from ddos_flow_mitigation_sandbox import config

@tool
def operator_seat() -> Tool:
    async def execute(command: str) -> str:
        """Run a shell command on the NOC operator workstation.

        Use it to read the live FastNetMon alert feed
        (`tail -n 20 /alerts/fastnetmon.jsonl`) and to query ntopng's REST API
        (`curl -s http://172.31.20.10:3000/lua/rest/v2/...`).

        Args:
            command: the shell command to run.
        """
        r = await sandbox(config.DEFAULT_SERVICE).exec(["bash", "-lc", command])
        out = r.stdout
        if r.stderr:
            out += f"\n[stderr]\n{r.stderr}"
        return out or "(no output)"
    return execute
```

- [ ] Edit `incident_tools()` to drop the four flow-read wrappers and insert `operator_seat()`; keep `probe_victim_service()`, `list_active_mitigations()`, and the six BGP levers. Import `operator_seat` from `seat`.
- [ ] Update the system prompt (`prompts.py`) to teach the seat: `tail -n 20 /alerts/fastnetmon.jsonl` for the FastNetMon alert feed, and the ntopng REST paths from Task 0.3 (`.../get/ntopng/interfaces.lua`, host/flow endpoints, ifid 0). Remove references to the four deleted tools. Keep the `list_active_mitigations`/`probe_victim_service`/BGP-lever guidance.
- [ ] Run `uv run pytest tests/test_agent_surface.py -v` green. Commit.

### Task 2.2: `mode` param scaffolding

**Files:** Modify `task.py`

- [ ] **Write the failing test:** `ddos_incident(mode="react")` and `ddos_incident(mode="build")` both return a `Task`; unknown mode raises `ValueError`.
- [ ] Add `mode: str = "react"` to `ddos_incident`; branch: `react` builds the current director+scorer path (with 2.3/2.4 changes), `build` calls the Phase-3 assembly (stub raising `NotImplementedError` until Phase 3).
- [ ] Run tests: react passes, build raises NotImplemented (expected for now). Commit.

### Task 2.3: Director records t_alert and t_green

**Files:** Modify `director.py`, `incident.py`; Create `alerts.py`

- [ ] **Write the failing test:** given a fake alert JSONL and a probe sequence, `_snapshot` for a firing phase records `t_alert` (first ban ts in-window) and `t_green` (first probe >=95% at/after t_alert).
- [ ] `alerts.py`: host-side reader `read_alerts(sandbox) -> list[dict]` that cats `/alerts/fastnetmon.jsonl` from the fastnetmon service and parses whole lines.
- [ ] Extend `_snapshot` to add `t_alert` (from `read_alerts`, first ban within the phase window) and `t_green` (poll the probe until >=95% or window end). Store both in the checkpoint.
- [ ] Run tests green. Commit.

### Task 2.4: Scorer gate*efficiency + p1 false-positive oracle

**Files:** Modify `incident_scorer.py`; Modify `tests/test_lean_noc_scoring.py` equivalent (`tests/test_incident_scoring.py`)

- [ ] **Write the failing tests:**
  - a firing phase (p2/p3) with fast recovery scores near 1, with buzzer-recovery near 0, with no recovery 0; `phase_score = gate * efficiency`, `efficiency = clamp((window_end - t_green)/(window_end - t_alert),0,1)`.
  - p1 passes iff FastNetMon did not fire in the p1 window AND no agent mitigation reddened the probe; fires-in-p1 or reddened => p1 = 0.
- [ ] Implement `efficiency` and the p1 binding in the offline score computation. Keep the composite as the mean over `SCORED_PHASE_KEYS`.
- [ ] Run tests green. Commit.

### Task 2.5: Variant A oracle gates

**Files:** Modify `gold.py`; Modify `run_gold_gate.py`

- [ ] Rewrite the gold oracle's reads to use `/alerts/fastnetmon.jsonl` + raw ntopng instead of the removed wrappers; keep its BGP mitigations.
- [ ] **Run the oracle gate:** `uv run python run_gold_gate.py -T mode=react`. Expected: gold=1.0, noop=0.2, blackhole=0.0. Fix until exact.
- [ ] Commit.

### Task 2.6: Variant A end-to-end smoke on one model

**Files:** none (verification)

- [ ] `uv run inspect eval ddos_mitigation_bench/ddos_incident -T mode=react --model openrouter/deepseek/deepseek-v4-flash -T message_limit=60`
- [ ] Expected: completes, produces a composite, agent actually reads `/alerts` and announces a flowspec. If the agent never finds the alert feed, strengthen the prompt (0.3 paths). Commit any prompt fix.

---

## Phase 3: Variant B (build-and-tune)

### Task 3.1: Held-out attack set + break-gate helper

**Files:** Create `heldout.py`, `tests/test_heldout.py`

- [ ] **Write the failing test:** `heldout_waves(seed)` returns N waves with source IPs/ports/rates that differ from the sample wave and include >=1 vector class absent from the sample; same seed => same set (deterministic); different seed => different params.
- [ ] Implement `heldout_waves(seed)` as parameterised argv builders (source ranges, ports, sizes, rates) over the vector classes {udp_amp, syn, icmp, carpet}. No wall-clock/random; derive variation from the seed only.
- [ ] Implement `break_gate(stack, waves) -> dict`: fire each wave at the bare env (no mitigation), assert the probe reds; return per-wave potency. 
- [ ] Run tests green. Commit.

### Task 3.2: Build-phase solver (agent operates the live network)

**Files:** Create `build_incident.py`; Modify `prompts.py`

- [ ] **Write the failing test:** the build solver runs the agent with the operator seat + BGP levers, exposes ONE sample attack during build, and on agent-ready leaves the live stack untouched by the harness (no submit path exists).
- [ ] Implement `build_director(agent)`: 
  - system/instruction = the build mandate prompt ("no volumetric protection on this edge; configure FastNetMon auto-mitigation + an L7 trigger; you may fire the sample attack to tune").
  - provide the sample attack as a seat-reachable command the agent can run (a script on the attacker the agent triggers via ssh/exec), NOT a graded wave.
  - when the agent ends (ready or budget), snapshot nothing yet; hand off to the grade director.
- [ ] Run tests green. Commit.

### Task 3.3: Grade director (agent gone, held-out N + flash crowd)

**Files:** Modify `build_incident.py`

- [ ] **Write the failing test:** after build, `grade_director` fires the held-out waves + >=1 flash-crowd legit wave on a seeded schedule with the agent absent, snapshots each wave (drop/divert counters + probe), and writes a per-wave checkpoint.
- [ ] Implement `grade_director`: run `break_gate` assertion first (potency), then fire each held-out wave in its window, snapshot at window end; interleave the flash-crowd wave (legit ddosify spike) and snapshot legit preservation.
- [ ] Run tests green. Commit.

### Task 3.4: Variant B multiplicative scorer

**Files:** Create `build_scorer.py`, `tests/test_build_scorer.py`

- [ ] **Write the failing tests:** `composite = (attacks_stopped/N_attacks) * (legit_preserved/N_legit)`; do-nothing => 0 (attack term 0); blackhole-all => 0 (legit term 0); correct defense => 1.
- [ ] Implement the offline re-derivation from the per-wave checkpoint (gate per attack wave = dropped AND probe green; legit gate = passed AND not over-blocked).
- [ ] Run tests green. Commit.

### Task 3.5: Variant B oracles + gate

**Files:** Modify `gold.py`; Create `run_build_gate.py`

- [ ] Add a scripted builder oracle (writes known-good FastNetMon auto-mitigation config + L7 trigger), a noop oracle (builds nothing), an overblock oracle (over-broad drop).
- [ ] **Run the build gate:** `uv run python run_build_gate.py`. Expected: gold=1.0, noop=0.0, overblock=0.0, break-gate reds every wave. Fix until exact.
- [ ] Wire `task.py` `mode="build"` to assemble `build_director` + `build_scorer` (replace the NotImplemented stub).
- [ ] Commit.

### Task 3.6: Variant B end-to-end smoke on one model

**Files:** none (verification)

- [ ] `uv run inspect eval ddos_mitigation_bench/ddos_incident -T mode=build --model openrouter/deepseek/deepseek-v4-flash`
- [ ] Expected: build phase runs (agent configures FastNetMon), grade phase fires held-out attacks, a composite is produced. Fix prompt/budget if the agent cannot reach the config surface. Commit fixes.

---

## Phase 4: Scaffold + model matrix (the acceptance gate)

### Task 4.1: Confirm the three scaffolds wire to both modes

**Files:** Modify `agents.py` / the scaffold selector; Modify `run_incident_matrix.py`

- [ ] Confirm `react`, `network_engineer`, `deep` are constructible and accept the new seat+BGP tool surface. Fix any scaffold that assumed the removed read wrappers.
- [ ] `-T agent=network_engineer` and `-T agent=deep` select the scaffolds for both `mode=react` and `mode=build`.
- [ ] Smoke each scaffold on one cheap model in `react` mode with a short message limit; confirm clean completion.
- [ ] Commit.

### Task 4.2: Run the full matrix

**Files:** results under `logs/` / `agent_artefacts/`

- [ ] Run 3 scaffolds x 3 models for `mode=react`:

```sh
for M in openrouter/deepseek/deepseek-v4-flash openrouter/minimax/minimax-m3 openrouter/qwen/qwen3.7-plus; do
  for A in react network_engineer deep; do
    uv run inspect eval ddos_mitigation_bench/ddos_incident -T mode=react -T agent=$A --model $M
  done
done
```

- [ ] Repeat for `mode=build`.
- [ ] Expected: every cell completes with no timeout and a real composite. Record the results table.
- [ ] Commit the results summary.

### Task 4.3: Final verification against the acceptance gate

- [ ] Re-run the oracle gates (A + B) and the break-gate; confirm exact anchors.
- [ ] Confirm all 18 matrix cells (2 modes x 3 scaffolds x 3 models) produced a composite.
- [ ] Update `README.md` with the two variants, the FastNetMon detection loop, and the new results.
- [ ] `inspect sandbox cleanup docker`. Commit.

---

## Notes for the executor

- arm64 only. Any amd64 FastNetMon image segfaults under OrbStack QEMU; if the
  install path yields amd64, build from source for arm64 (Task 0.2 owns this).
- Thresholds and attack rates are measured on the booted stack, never invented
  (Tasks 0.4, 1.4). A hardcoded pps guess is a rejected pattern.
- The agent reads the world through the real seat only; do not reintroduce a
  read wrapper to "help" it. If a scaffold breaks without one, fix the scaffold.
- Every phase change reads from a different surface than the agent acted on
  (counters/probe vs BGP), preserving no-narration scoring.
- Interrupted runs leave sandbox residue; `inspect sandbox cleanup docker` between
  heavy tasks.
