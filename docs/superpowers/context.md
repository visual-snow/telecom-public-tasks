# network_deployment v4 — execution context

Updated: Phase 1 (744a8d9)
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

## Mental model after last simplify pass

(one mermaid diagram + the side-effect list the simplifier verified)

```mermaid
flowchart LR
    N[no simplify pass has run yet]
```
