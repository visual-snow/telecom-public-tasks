# network_deployment v4 — execution context

Updated: Phase 2 (ced6eff)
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
| 3 / Task 12 stale-ceiling sweep | done | plan grep (`latency-floor\|0.33\|0.326\|ceiling` over README.md, network_deployment/README.md, findings/) hit list: `network_deployment/findings/matrix-v3.0.0.md:27` ("config scores 0.326.", closing the lines 24–27 bullet "the latency dimension caps booted samples near 0.25–0.34 by construction; a perfect config cannot score 1.0 on this substrate. The reference golden config scores 0.326.") — describes the v3 cap as current substrate behavior. No hits in either README. Prose untouched; awaiting user before/after sign-off for the findings update | this commit |

## Mental model after last simplify pass

Phase 2 simplify (Task 8): **no findings** — single-pass review (Agent tool
unavailable, so no 4-agent fan-out); verdict: simplest approach, candidates
rejected were foreground wait (serializes UPF boot behind subscriber load),
bash integer math for the delay (bash has no floats; awk is one call),
PDB-table dedup across bash/Python (needs a generator; live contracts catch
drift), and inlining the single-use `SCRIPTS` test constant (plan-specified
verbatim, zero cost).

```mermaid
flowchart TD
    subgraph phase2 [Phase-2 side-effects]
        RW[agent_config volume ro -> rw for subscriber] --> F[/config/deployed_5qi written after mongosh load/]
        F --> BG[background subshell in entrypoint-upf.sh polls for the file]
        BG --> Q[netem qdisc on ogstun in UPF netns\ndelay = max0 of 0.26 x PDB - 0.9 ms, limit 20000]
    end
```

| Side-effect | Complexity it costs |
| --- | --- |
| rw volume on subscriber | subscriber can now write /config; one line of write surface, no other service loosened |
| /config/deployed_5qi file | one extra mongosh --eval at load; reads deployed Mongo state, never the transcript |
| background poll subshell | one detached loop per UPF boot; sleeps 1 s until the file is non-empty, exits after one qdisc call |
| qdisc in UPF netns | one netem on ogstun egress (downlink leg = full RTT delay); unknown 5QI applies none, RTT stays sub-floor |
