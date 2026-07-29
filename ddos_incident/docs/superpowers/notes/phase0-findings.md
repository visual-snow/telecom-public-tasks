# Phase 0 findings

## Task 0.2: FastNetMon arm64 build spike

De-risk spike: produce a RUNNING `fastnetmon` daemon on native linux/arm64 (Apple
Silicon, OrbStack, `docker context = orbstack`), plus the config facts the integration
needs. Result: WORKS. FastNetMon Community 1.2.9, native arm64, boots in ~10s.

### Winning install method (verbatim)

The official installer, using the arm64 binary, with `CI=true` set:

```dockerfile
FROM debian:12
ENV CI=true
RUN apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends curl ca-certificates \
 && curl -sSL https://install.fastnetmon.com/installer_arm64 -o /tmp/installer \
 && chmod +x /tmp/installer \
 && /tmp/installer -install_community_edition </dev/null
```

- `fastnetmon --version` -> `Version: 1.2.9 394fbe06`, prints `BUILT_OK`.
- Community edition is a PREBUILT arm64 binary package (no source build); the installer
  just pulls libncurses + libnsl2 and drops the binary. ~10s total.
- **`CI=true` is mandatory.** Without it the installer blocks forever on an interactive
  `Please provide correct work email:` prompt that loops on EOF in a non-tty (it hangs
  with no output and never adds any apt repo). `-do_not_check_license` does NOT skip it.
  The maintainer's own `src/Dockerfile` sets `ENV CI=true` for exactly this reason.
- `curl -sSL https://install.fastnetmon.com | bash` (attempt a) is DEAD: that URL now
  serves a GCS bucket listing (XML), not a script. Use the `installer_arm64` binary.
- No public apt repo / no official community Docker image to shortcut with: community
  packages are gated behind email-registration + a per-install token, and Docker Hub only
  has `fastnetmon/fastnetmon-advanced` (the paid edition). So the installer-binary path is
  the one that works. Source build (attempt c) not needed.

Install layout:
- Binary: `/opt/fastnetmon-community/app/bin/fastnetmon` (+ `fastnetmon_client`,
  `fastnetmon_api_client`). The Dockerfile symlinks `fastnetmon` onto PATH.
- Config: `/etc/fastnetmon.conf` (INI-ish `key = value`, one per line; installed, 387 lines).

### Config facts (exact keys, from the installed 1.2.9 `/etc/fastnetmon.conf`)

| Need | Key(s) | Default |
|---|---|---|
| Config file | `/etc/fastnetmon.conf`, `key = value` lines | - |
| Per-host pps threshold | `threshold_pps` | `20000` |
| Per-host bandwidth threshold | `threshold_mbps` (unit is **Mbit/s**, not raw bps) | `1000` |
| Per-host flows threshold | `threshold_flows` | `3500` |
| Which counter triggers a ban | `ban_for_pps`, `ban_for_bandwidth`, `ban_for_flows` | `on`, `on`, `off` |
| Capture mode: AF_PACKET | `mirror_afpacket` | `off` |
| Capture mode: AF_XDP / netmap / pcap | `mirror_afxdp`, `mirror_netmap`, `pcap` | all `off` |
| Interfaces to sniff | `interfaces` (comma-separated; `any` allowed for pcap) | `eth3,eth4` |
| AF_PACKET fanout | `mirror_af_packet_fanout_mode` | `cpu` |
| Notify-script hook | `notify_script_path` | `/usr/local/bin/notify_about_attack.sh` |
| Master mitigation/action switch | `enable_ban` (+ `enable_ban_ipv6`) | `on` |
| **Automatic BGP mitigation** | `exabgp`, `gobgp` | both `off` |
| Redis store | `redis_enabled` (+ `redis_host`, `redis_port`) | `off` |
| Usage phone-home | `disable_usage_report` | `off` (hourly to community-stats.fastnetmon.com) |
| Ban lifetime / unban | `ban_time` (=1900, `0` disables unban), `unban_only_if_attack_finished` | - |

Per-protocol variants exist too: `threshold_tcp_pps`, `threshold_udp_pps`,
`threshold_icmp_pps`, and `..._mbps`, gated by `ban_for_tcp_pps` etc. (all `off` by default).

**Auto-mitigation OFF, detection ON (the design the task asked for):**
- `exabgp = off` and `gobgp = off` are the automatic-BGP-mitigation toggles. Both are
  OFF by default, so no blackhole is announced. The agent flips `gobgp = on` later to
  announce banned /32s to the router's gobgpd (the router image already bundles GoBGP).
- Keep `enable_ban = on` so a detection still fires the `notify_script_path` hook (our JSON
  alert). `enable_ban = off` would suppress the notify callback entirely -> no detection
  signal. So: `enable_ban=on` + `gobgp=off`/`exabgp=off` = "detect + alert, don't mitigate."

### Notify script calling convention (critical; verbatim from upstream `notify_about_attack.sh`)

FastNetMon exec's `notify_script_path` with positional argv:

```
$1 = client IP   (host under attack for "incoming"; attack source for "outgoing")
$2 = direction   "incoming" | "outgoing"
$3 = attack power in packets per second
$4 = action      "ban" | "unban"
```

STDIN:
- On **`ban`**: FastNetMon streams attack details + a packet sample on stdin. The script
  MUST read stdin to EOF (`cat`) or **FastNetMon crashes**.
- On **`unban`**: nothing on stdin.

The example script is NOT installed by the community package (only the `notify_script_path`
key is set, pointing at a path that does not exist -> the daemon logs
`[ERROR] We can't find notify script ...` and runs on without it). We ship our own.

### Log dir / dependencies

- Default log file: `/var/log/fastnetmon.log` (override with `--log_file`; container use:
  `--log_to_console`). `logging_level = info`; syslog off by default.
- Attack-detail dir: `/var/log/fastnetmon_attacks` MUST exist or the daemon logs
  `[ERROR] Folder for attack details does not exist: ...` on start (`mkdir -p` it).
- **Redis needed? NO.** `redis_enabled = off` by default; redis is only for optional
  attack-detail export. Dependency-light: the daemon runs with zero external stores.

### Daemon run flags

`--configuration_file <path>`, `--log_file <path>`, `--log_to_console`, `--daemonize`,
`--configuration_check` (validate + exit 0), `--pid_logic`. Foreground container command:
`fastnetmon --configuration_file /etc/fastnetmon.conf --log_to_console`.

### netns capture (share ntopng's interface): YES

Verified: a fastnetmon container joined to another container's network namespace
(`--network container:<X>`, i.e. compose `network_mode: service:X`) with `NET_RAW`
(+`NET_ADMIN`) captures the shared `eth0`:

```
[INFO] AF_PACKET plugin started
[INFO] AF_PACKET will listen on eth0 interface
[INFO] Start AF_PACKET worker process for eth0 with fanout group id 15 on CPU 0..N
```

AF_PACKET is a namespace-local PF_PACKET socket, so it works in a joined netns and
coexists with ntopng's libpcap on the same interface (each opens its own socket, both get
copies). This is the intended wiring: FastNetMon shares the victim netns and sniffs the
same `eth0` ntopng sniffs.

Benign warning on boot: `[ERROR] Unknown FANOUT mode: switched to default (CPU)` — the
`mirror_af_packet_fanout_mode = cpu` value reads empty and self-corrects to the intended
CPU default. Present in the stock config too; not worth chasing for the spike.

### Dockerfile: BUILDS + RUNS

`topology/fastnetmon.Dockerfile` (installs via the winning method, COPYs
`fastnetmon.conf` + `notify.sh`, `mkdir`s the log dirs, config-checks at build time, CMD
runs the foreground daemon). Verified:
- `docker build --platform linux/arm64 -f fastnetmon.Dockerfile -t ddos_flow_mitigation_sandbox-fastnetmon .` -> exit 0.
- Image arch `arm64/linux`. Booting it: `AF_PACKET plugin started`, listens on eth0,
  notify.sh found (no missing-script error), attack dir present. Config-check exits 0.

Shipped config = the real installed 1.2.9 `/etc/fastnetmon.conf` with only the structural
sandbox keys flipped (all marked with a `ponytail:` comment): `mirror_afpacket = on`,
`interfaces = eth0`, `notify_script_path = /usr/local/bin/notify.sh`,
`disable_usage_report = on`. Thresholds left at upstream defaults (the eval tunes them;
no AI-invented seed values). `notify.sh` appends one JSON line per event to
`$FNM_ALERT_LOG` (default `/var/log/fastnetmon/alerts.jsonl`) and drains+persists the ban
stdin details.

Files:
- `env_recipes_telco/recipes/ddos_flow_mitigation_sandbox/src/ddos_flow_mitigation_sandbox/topology/fastnetmon.Dockerfile`
- `.../topology/fastnetmon.conf`
- `.../topology/notify.sh`
