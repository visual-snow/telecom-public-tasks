# GUI seat — a human seat for network_deployment

> **⚠️ EXPERIMENTAL FEATURE.** This is a working demo, not part of the
> evaluation. Model runs are unaffected: every seat service is gated behind
> `COMPOSE_PROFILES=human` and stays down by default. The Inspect human-run
> wiring is designed but has not been exercised end to end (§7). Do not rely
> on this for scoring or baselines yet.

**Date:** 2026-08-07 · **Runtime code:** `network_deployment/environment/gui/` (must live under `environment/` because the compose file mounts and builds from it) + profile-gated services in `network_deployment/environment/compose.yaml` · **This directory:** the report, demo recording (`img/demo.mp4`, `img/demo.gif`), and the script that records it (`record_demo.py`)

## 1. What this is

A browser console over the network_deployment environment so that a **human can be evaluated on the same task as the agent** (WebArena / TheAgentCompany / HCAST methodology), which doubles as the demo product. It is six extra compose services gated behind `COMPOSE_PROFILES=human`. A model run boots the identical 17 services it always has; with the profile on, a person gets, at `127.0.0.1:9180`:

| Tab | What it is | Backed by |
|---|---|---|
| Customer | The episode's work order rendered as a chat from the operator | `operator/service_requests.json`, selected by `SAMPLE_METADATA_DOMAIN` |
| Terminal | Real shell on the deployment workspace (ttyd) | Twin of `Dockerfile.tools`, same `/templates` + `/config` mounts |
| Editor | Browser file editor over the deliverables | filebrowser on the `agent_config` volume |
| Network | Commissioning board: 5 steps, grey → green | The NFs' own 3GPP TS 28.552 Prometheus endpoints + a live round-trip probe |
| Subscribers | Official Open5GS WebUI, auto-signed-in | The same MongoDB the UDM authenticates against |
| Grid | All work surfaces at once | — |

Nothing on screen is simulated: the terminal writes the files the environment boots from, the board reads counters the core exports itself, and the RTT tile is a real ping through the UE's GTP-U tunnel.

![10-second demo](img/demo.gif)

*Ten seconds of a scripted agent at the seat: it reads the customer order, lists the deployed configuration and its 5QI in the Terminal tab, checks the provisioned IMSIs in the signed-in Subscribers WebUI, and lands on the green commissioning board with the round-trip inside the SLA band (`img/demo.mp4` is the original video; recorded live against the running stack, nothing staged).*

![Customer tab](img/customer-tab.png)

## 2. How it connects to the evaluation

**Wired to the environment, deliberately not wired to the evaluation logic.**

- Terminal/Editor share the `agent_config` volume with the workspace, so `touch /config/READY` typed in the browser boots the same network the scorer probes.
- The WebUI writes the same `subscribers` collection the core serves.
- The scorer never reads the GUI; the GUI cannot run in a model arm (profile off ⇒ services absent). The artifact-not-trajectory scoring rule is untouched.
- Intended human-baseline flow: `COMPOSE_PROFILES=human` + Inspect's `human_cli` solver. Inspect keeps the instructions, clock, submission, and the shared scorer; the console is the workbench.

```sh
COMPOSE_PROFILES=human uv run inspect eval src/network_deployment/task.py@network_deployment \
  --solver inspect_ai/human_cli
```

Standalone demo (no Inspect, no clock/scorer):

```sh
cd network_deployment/environment
COMPOSE_PROFILES=human SAMPLE_METADATA_DOMAIN=healthcare docker compose -p gui-demo up -d --build
open http://127.0.0.1:9180/
```

## 3. Design history (three iterations in one day)

**v1 — Zabbix alarm board (built, verified, rejected).** Research pointed at the lean_noc pattern from the-ghost-change (Zabbix + GLPI + seat proxy, 904 MiB measured). We built the Zabbix arm: it worked — alarms carried literal 3GPP counter names, the ladder resolved itself live — but it was the wrong *fiction*: alarms presuppose an established network that broke. network_deployment's story is an engineer commissioning a network that does not exist yet; a board full of "not exporting metrics" before any deployment reads as a bug. Zabbix belongs to the-ghost-change's incident world and was removed entirely.

![v1 Zabbix board, rejected](img/v1-zabbix-rejected.png)

**v2 — Customer chat + commissioning board.** The work order becomes a chat; monitoring becomes a *commissioning checklist* that is grey ("not deployed yet — not an error") and turns green as the deployment boots. No monitoring stack at all: the board polls each NF's `/metrics` through nginx.

**v3 — Actuation.** v2 had no way to *do* the work from the browser. Added the Terminal tab (ttyd twin of the workspace), the Editor tab (filebrowser), and the round-trip verifier that drives step 5.

## 4. End-to-end verification

The full episode loop was executed through the seat itself: `cp /templates/* /config/`, every `REPLACE_*` placeholder filled for the hospital-surgery-robot order (PLMN 999/70, provisioned IMSI, 5QI 85), `touch /config/READY`. The 17-service core + RAN booted from those files and the board walked itself green: core online → gNB connected → UE registered → PDU session → round-trip verified. Final state **SERVICE LIVE 5/5, RTT 2.152 ms at 0 % loss** — inside the order's 1.6–3.6 ms SLA band, because 5QI 85 drove the PDB-derived delay shaping exactly as the eval intends.

Before deployment · after deployment:

![Commissioning board, pre-deployment](img/commissioning-grey.png)
![Commissioning board, service live](img/commissioning-live.png)
![Subscribers tab signed in](img/subscribers-tab.png)

## 5. Findings that matter beyond the GUI

1. **UE registration race → a correct config can score 0.** If the UE attaches before the subscriber row is queryable through UDR/UDM, the AMF answers 404 → Registration reject cause 11 ("PLMN not allowed") → UERANSIM marks the PLMN **permanently forbidden** and never retries. Observed live; recovered only by restarting the UE. `entrypoint-ue.sh` gates on READY and gNB DNS, not on subscriber provisioning. Worth fixing in the eval deliberately (e.g. gate the UE on `deployed_5qi` existing, or restart `nr-ue` on deregistration).
2. **Open5GS 2.6.4's UPF N3 packet counters never increment** (`fivegs_ep_n3_gtp_*` stay 0 under confirmed tunnel traffic; `upf_qosflows` reads −2). Any "traffic flows" signal at this version must be an actual round-trip, which is what `seat-verify` does (5 pings / 10 s inside the UE netns — negligible next to the scorer's iperf3, but present in human-arm latency).
3. **The 2.6.4 WebUI ships without an admin account** (self-creation landed later), and the salt/hash pair in the Open5GS docs is a 64-byte truncation from an older library — its webui verifies a **512-byte** pbkdf2-sha256 key (passport-local-mongoose 7.1.2). `gui/seed_account.js` carries the correct pair for `admin`/`1423`; PBKDF2's prefix-stability is why the docs' pair looks right and fails.
4. **Canvas kills Inspect's browser tool** (accessibility-tree only). Grafana timeseries panels are unreadable to it; every surface here is server-rendered DOM or plain HTML on purpose, so later agent-side browser parity stays possible.
5. Smaller: the openverso WebUI listens on **3000** (not the documented 9999); `ttyd` is not in Debian trixie (static release binary pinned instead); `networkstatic/iperf3:latest` in the eval compose is unpinned (pre-existing, untouched).

## 6. Eval-visible changes made (approved)

- `metrics:` stanza (`- {addr: 0.0.0.0, port: 9090}`, 2.6.4 list form) added to the agent-authored `templates/{amf,smf,upf}.yaml` and fixed `config/pcf.yaml` — pre-seeded observability, per decision. NFs were previously silent.
- README gains a short *Human seat* section. Everything else lives under `environment/gui/` + profile-gated compose services; contract tests still pass and the default service list is unchanged.

## 7. Not wired yet (the "later on" list)

1. **A real Inspect human episode** end to end (`human_cli` + seat): designed, never run. First run also confirms sample-metadata interpolation inside Inspect proper.
2. **Submission from the browser.** `task start/submit` live in the workspace container where `human_cli` installs them; the browser Terminal is a twin sharing the volume. The lean_noc fix (terminal tab SSHes into the real workspace) needs sshd in `Dockerfile.tools` — one small eval-image change, decide deliberately.
3. **Agent browser parity.** Model arms keep bash/python; giving the agent these same tabs is a solver change (Inspect `web_browser` tool). Surfaces are DOM-ready for it.
4. **Screen recording for human baselines** (Inspect records the terminal only; HCAST used Loom).
5. **UE race fix** in the eval (finding 1).
6. Subscriber-form UX check in the WebUI (backend API verified working; a user report of failed adds is unreproduced pending exact symptom).

## 8. Research base (session summaries)

Three parallel research reports fed the design: Open5GS-native GUIs (official WebUI is a drop-in for our schema/version; community ecosystem otherwise thin or dead; free5GC webconsole schema-incompatible; NRF is a live topology API if ever wanted), the open-source NOC/OSS layer (Zabbix/GLPI/Semaphore viable at lab scale — measured, not estimated, in lean_noc; ONAP/OSM/Aether/NetBox/AWX disqualified on footprint or architecture; Grafana demoted for canvas), and human+agent eval packaging (Inspect `human_cli` gives same-sandbox human baselining free; port publishing via compose; reset must be `down -v`; no baked-in hostnames; zero outbound calls; license must allow redistributing pre-populated images; WebArena/TheAgentCompany pitfalls). Full reports in the session transcript of 2026-08-07.
