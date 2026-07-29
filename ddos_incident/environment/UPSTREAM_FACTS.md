# UPSTREAM_FACTS — ddos_flow_mitigation_sandbox

Ground truth measured on the target host (Apple Silicon, arm64, OrbStack) and from upstream
source, 2026-06-17. Consumed verbatim by the recipe; do not re-derive from memory.

## Substrate

- Host: linux/arm64, OrbStack, docker 28.5.2, compose v2.40.3, 10 CPU / 8 GB VM.
- amd64 emulation is unusable for this stack: persistent amd64 container Exited 255;
  `docker exec` into amd64 gives `exec format error`; detached amd64 ntopng died on
  `qemu: uncaught target signal 11`. Everything below runs arm64-native.
- OrbStack gotcha: static `--ip` on `docker run`/`network connect` throws "Address already in
  use" even on a fresh subnet; let docker auto-assign and read back with `docker inspect`.

## Images (all arm64-native, verified)

| Service | Image | Notes |
|---|---|---|
| ntopng | built locally `ddos-spike/ntopng:arm64` (527 MB) | from `debian:bookworm-slim` + ntop Pi arm64 apt repo (see Dockerfile below) |
| redis | `redis:7-alpine` | multi-arch arm64; needs a healthcheck gate (see ntopng start) |
| nginx | `nginx:stable-alpine` | multi-arch arm64; the HTTP victim |
| ddosify | `ddosify/ddosify:latest` | native arm64, `/bin/ddosify v1.0.6`; entrypoint is the binary |
| attacker | `debian:bookworm-slim` + `hping3` | also install `iproute2 procps curl` (slim lacks `ip`, `pkill`, `curl`) |
| router | `debian:stable-slim` + `nftables iproute2 procps` | in-path firewall (agent-verified) |

## ntopng (arm64 build) — VERIFIED

Dockerfile (real ntopng, arm64, from ntop Raspberry Pi repo; apt-stable has no arm64):

```dockerfile
FROM debian:bookworm-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends wget gnupg ca-certificates \
 && wget -q https://packages.ntop.org/RaspberryPI/apt-ntop.deb \
 && apt-get install -y ./apt-ntop.deb \
 && apt-get update \
 && apt-get install -y --no-install-recommends ntopng \
 && rm -rf /var/lib/apt/lists/* apt-ntop.deb
```

Result: `Architecture: arm64`, `ntopng 6.7.260617`, Community edition, real nDPI.

Start (capture a live interface, external/colocated redis, no auth):
```
ntopng -i eth0 -r 127.0.0.1:6379@0 -w 3000 --community --disable-login 1
```
- Default REST/web port 3000. `--disable-login 1` = no auth (call REST with no `-u`).
- redis is a HARD dependency and ntopng only retries it for ~11 s then exits 1. redis MUST be
  healthy before ntopng starts: give redis a healthcheck (`redis-cli ping`) and gate ntopng
  with `depends_on: redis: {condition: service_healthy}`. (Observed: amd64 redis under QEMU
  was too slow and ntopng exited; arm64 redis + healthcheck fixed it.)
- Live capture needs `cap_add: [NET_ADMIN, NET_RAW]`.
- ntopng shares the router/victim netns via `network_mode: "service:<owner>"`, so it captures
  that container's `eth0` and reaches redis on `127.0.0.1` (colocate redis in the same netns).

REST v2 endpoints (Community), all VERIFIED returning live data in the spike:
- ifid discovery: `GET /lua/rest/v2/get/ntopng/interfaces.lua` -> `rsp[].ifid` (eth0 was ifid 0).
- throughput + distinct sources + flows: `GET /lua/rest/v2/get/interface/data.lua?ifid=0`
  -> `throughput_bps`, `throughput_pps`, `num_flows`, `num_hosts`, `packets`.
- SYN-flood signature: `GET /lua/rest/v2/get/interface/tcp_flags_distribution.lua?ifid=0`
  -> `rsp[]` with labels `SYN`, `SYN/ACK`, `Other` and counts. (No per-flow TCP-flag field
  exists; this aggregate endpoint is the SYN discriminator.)
- top talkers by bytes: `GET /lua/rest/v2/get/interface/top/hosts.lua?ifid=0`
  -> `rsp[]` of `{label: ip, value: bytes}` (+ an aggregated "Other").
- protocol by flow count (t2): `GET /lua/rest/v2/get/interface/l7/stats.lua?ifid=0&ndpistats_mode=count`
  -> `rsp[]` of `{label: app, value: flows}`. SYN-flood flows show as `Unknown`, real HTTP as
  `HTTP` (nDPI does NOT name the attack; classify from flags + dispersion, agent derives label).
- active flows (5-tuple, l4, bytes): `GET /lua/rest/v2/get/flow/active.lua?ifid=0`.
- Response envelope: `{"rc":0,"rc_str":"OK","rsp":<payload>}`.

Measured (single attacker, hping3 SYN flood ~69 kpps, capturing victim eth0):

| Metric | Baseline W0 | Under SYN flood W1 |
|---|---|---|
| `throughput_bps` | 0 | 3,868,602 |
| `throughput_pps` | ~0 | 69,180 |
| `num_flows` | 3 | 170,394 |
| `num_hosts` (distinct sources) | 4 | 156,613 |
| `tcp_flags_distribution` SYN | n/a | 170,370 (vs SYN/ACK 157,240) |
| `l7/stats count` | n/a | Unknown 125,658 / HTTP 44,733 |

## hping3 (attacker, TReX contract swap) — VERIFIED arm64

- `/usr/sbin/hping3`, native arm64; needs `cap_add: [NET_RAW, NET_ADMIN]`.
- SYN flood (W1): `hping3 -S --flood --rand-source -p 80 <victim-ip>`
  -> emits `S set`, `40 headers + 0 data bytes` (tiny SYN), randomized source IPs. ntopng saw
  156k distinct sources from `--rand-source` (dispersion is real and captured at link layer,
  pre-`rp_filter`, so boundary #9 is satisfied at the capture surface).
- UDP amplification (W2): `hping3 --udp -s 53 --keep -d <bytes> <victim-ip>` (and `-s 123`).
- Target by IP, not service name (resolve with `getent hosts <svc>` first).

## nftables router (VyOS contract swap) — VERIFIED arm64 (by research agent on this host)

- Base `debian:stable-slim` + `apt-get install -y nftables iproute2 procps`; arm64-native,
  `nft v1.1.x`. `net.ipv4.ip_forward` defaults to 1 in-container; set explicitly anyway.
  Needs `privileged` (or `cap_add: NET_ADMIN`).
- Two segments: router attached to both docker networks; hosts add
  `ip route add <other-subnet> via <router-ip-in-their-segment>` (host containers need
  `cap_add: NET_ADMIN`).
- Rules (forward hook = in-path transit), mapping the submission ACL surface:
  ```
  nft -f - <<'EOF'
  table ip filter {
    chain forward {
      type filter hook forward priority filter; policy accept;
      tcp flags syn / syn,ack ip daddr <victim-net> counter drop comment "drop_syn"
      udp sport { 53, 123 } counter drop comment "drop_udp_reflect"
      ip saddr <range> counter drop comment "drop_src_range"
      ct state established,related counter accept
    }
  }
  EOF
  ```
- Validate (candidate): `nft -c -f <file>`. Commit (atomic, whole-ruleset transactional):
  `nft -f <file>`. Rollback: snapshot `nft list ruleset > known-good.nft`, restore with
  `nft -f known-good.nft`.
- Per-rule drop counters: `nft -a list chain ip filter forward` (shows `counter packets N
  bytes N` per rule). Reset for repeatable runs: `nft reset counters table ip filter`.
  Per-interface: `ip -s link show <iface>`.
- Verified: 6 SYNs A->B made the SYN rule read `packets 6`; 2 pings from a source in the range
  made the range rule read `packets 2`; ICMP A->B still forwarded (ttl 63, 0% loss).

## ddosify (legit load + victim probe) — VERIFIED arm64

- `ddosify -t http://nginx:80/ -n <iters> -d <secs> -l linear -o stdout-json` (steady, W0).
- Flash crowd (W3): `-l waved` (oscillating). Load types are exactly `linear|incremental|waved`.
- JSON output: read `.steps."1".status_code_dist` ({200:.., 5xx:..}) and `.steps."1".fail.count`
  (timeouts/refused). Overall success = `success_count/(success_count+server_fail_count+assertion_fail_count)`.
  To make 5xx count as failures, add a step `assertion: ["equals(status_code,200)"]`.
- No eBPF/root for the CLI load engine (eBPF is only the separate Alaz k8s agent).

## L7 degradation + recovery — RESOLVED in the build loop (verified live 2026-06-17)

The SYN-backlog path does NOT degrade the victim on this OrbStack arm64 host. Measured live
with `/proc/net/tcp` + `/proc/net/netstat` (the victim's nginx:stable-alpine has no `ss`/`nstat`,
which made round 1 read a false "SYN_RECV 0"): under `hping3 -S --flood --rand-source` the listen
queue IS hammered (ListenDrops ~486k, ListenOverflows ~8k, SYN_RECV on :80 ~7) with syncookies=0,
somaxconn=8, tcp_max_syn_backlog=8, but the legit ddosify/curl probe still completes ~100% (its
real-source SYN wins a backlog slot and the embryonic spoofed ones are RST'd and churn out faster
than they tie it up; TCP SYN-retransmit covers the rest). So a spoofed SYN flood cannot reliably
degrade availability here. Confirmed across rand-source and fixed-source floods.

The faithful degradation is a connection-holding HTTP-level slow-read (`w4_slowread_multi`):
- A **source-bound python slowloris** (`/attacker/slowread_multi.py`, launched by
  `/worlds/w4_slowread_multi.sh`) aliases 24 source IPs (`172.31.10.20..43`) on the attacker's
  `eth0` and rotates partial, byte-trickled HTTP requests across them, holding nginx
  `worker_connections` open so the legit ddosify probe genuinely drops below 100%.
- The trickle interval must be shorter than nginx `client_header_timeout` (10s), else nginx reaps
  the partial-header connection before it is held; `SLOWREAD_TRICKLE_S=3` holds during the attack
  yet reaps within ~10s once the flows are terminated.
- **The attacker sources interleave with the legit ddosify range**, so no single source-CIDR
  drop separates attacker from legit; the recovery path is L7 termination at the scrubber, reached
  by a real Flowspec **scrub-divert** (the divert NAT masquerades the return path; haproxy caps the
  slow connections). Once diverted+terminated, nginx reaps the held connections at
  `client_header_timeout` and the legit probe recovers, with the divert/drop Netfilter counters
  moving on real attacker packets. Teardown kills the generator + world script by their
  `[x]pattern` markers and removes the source aliases.

The drop/divert side is real Netfilter on real packets (ct-state passes legit); the multi-source
slow-read is the degrade->mitigate->recover world.

## Cleanup

Spike torn down with `docker compose down -v`; zero container/network residue verified. The
`ddos-spike/ntopng:arm64` image is kept for the recipe build.
