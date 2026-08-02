# network_deployment v4 — execution context

Updated: Phase 3 (6a012df)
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
| 1 / Task 4 corpus check | done | AN/CN-PDB split retrieved (TS 23.501 §5.7.3.4: CN PDB defined, "5G-AN PDB = PDB − CN PDB") but no numeric split in the corpus text, so no citation adopted; declared-constant wording kept | 744a8d9 |
| 1 | closed | dataset suite green | 744a8d9 |
| 2 | closed | static suite green, compose config ok | ced6eff |
| 3 / Task 13 simplify | closed | ruff exit 0; static suite 21 passed / 5 deselected; one finding applied (DELAY_MULT substitution in wrong-5QI test) | this commit |
| 3 / Task 12 stale-ceiling sweep | done | plan grep (`latency-floor\|0.33\|0.326\|ceiling` over README.md, network_deployment/README.md, findings/) hit list: `network_deployment/findings/matrix-v3.0.0.md:27` ("config scores 0.326.", closing the lines 24–27 bullet "the latency dimension caps booted samples near 0.25–0.34 by construction; a perfect config cannot score 1.0 on this substrate. The reference golden config scores 0.326.") — describes the v3 cap as current substrate behavior. No hits in either README. Prose untouched; awaiting user before/after sign-off for the findings update | this commit |
| 3 | closed | live 5/5, oracle 8/8 >= 0.9999, null 0.0 | 6a012df |

## Mental model after last simplify pass

Phase 3 simplify (Task 13): **one finding applied** — the wrong-5QI test
hardcoded `0.26` twice where `DELAY_MULT` is defined in the same file, a
stale-constant risk with identical runtime value; substituted the constant
(no live re-run needed, value unchanged). Single-pass review (Agent tool
unavailable, so no 4-agent fan-out); verdict: with that substitution this is
the simplest approach. Verified the file stayed one-fixture/five-tests with
no retry wrappers (upstream contracts are trusted, failures fail fast).
Candidates rejected: dedup of `VALUES`/fill-script with run_reference.py
(the test drives docker compose exec, the script drives Inspect sandboxes;
importing the script would drag inspect_ai into static-suite collection and
couple two deliberately distinct substrates), and removing the test's
computationally unused `BASE_RTT_MS` (it is the declared calibration pair
Task 10 says to adjust in both entrypoint-upf.sh and the test).

```mermaid
flowchart TD
    subgraph phase3 [Phase-3 side-effects]
        MK[pytest live marker + addopts -m not live] --> DS[default suite deselects the 5 live tests]
        FX[module-scoped rtt_by_5qi fixture] --> B3[three sequential compose boots: 5QI 80, 84, 9\ndown -v before each and after the last]
        FX --> WS[template fill via docker compose exec in workspace\nwrites /config + READY]
        OR[run_reference.py per-sample oracle] --> M[REPLACE_5QI from state.metadata expected_qos\nanswer key never on the agent path]
        OR --> NL[--null solver + exit gates: oracle >= 0.95, null == 0.0]
    end
```

| Side-effect | Complexity it costs |
| --- | --- |
| live marker + addopts | two pyproject lines; live battery becomes opt-in (-m live), static suite stays seconds |
| module-scoped fixture | three stack boots shared by five tests; sequential by construction (one fixture, no parallelism) |
| compose-exec template fill | duplicates run_reference's VALUES/fill script; the price of keeping the live tests Inspect-free |
| per-sample oracle 5QI | one dict merge per solve; removes the fixed 5QI 9 that capped seven of eight samples |
| null anchor + score gates | one trivial solver and two exit-code branches; anchors floor (0.0) and ceiling (>= 0.95) |
