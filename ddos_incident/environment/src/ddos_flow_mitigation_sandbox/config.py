"""The single source of truth for the connect layer.

Every infra constant the recipe relies on lives here: where the compose stack and the
topology assets live on disk, the arm64 image tags, the compose service names and
networks, the ntopng REST v2 paths, the slow-read world id, and the live-measurement
windows. All values are taken from ``UPSTREAM_FACTS.md`` (verified against the real
arm64 containers on this host); none are re-derived from memory.

The recipe invents no data and computes no agent answers. Every flow statistic comes
from ntopng, every drop from nftables, every availability number from ddosify; the run
compares live measurements to real component readings, never to a hardcoded number.
"""

from __future__ import annotations

from pathlib import Path

# --- Where the stack and the topology assets live on disk --------------------

TOPOLOGY_DIR = Path(__file__).parent / "topology"
COMPOSE_FILE = TOPOLOGY_DIR / "compose.yaml"  # the real arm64 docker-compose stack
NTOPNG_DOCKERFILE = TOPOLOGY_DIR / "ntopng.Dockerfile"  # the arm64 ntopng build (UPSTREAM_FACTS)
ROUTER_DIR = TOPOLOGY_DIR / "router"  # entrypoint + base nft ruleset
BASE_NFT = ROUTER_DIR / "base.nft"  # the router's base ruleset (nft -c linted)
WORLDS_DIR = TOPOLOGY_DIR / "worlds"  # the slow-read traffic-profile script

# --- Router in-container paths (where the router reads rulesets at runtime) ---
# The router mounts ROUTER_DIR at /router, so its base ruleset is BASE_NFT as the
# container sees it. The agent's candidate ruleset is written to CANDIDATE_NFT_PATH,
# validated with `nft -c`, then committed with `nft -f`.
CONTAINER_BASE_NFT = "/router/base.nft"  # BASE_NFT seen from inside the router
CANDIDATE_NFT_PATH = "/tmp/candidate.nft"  # the agent's candidate ruleset on the router

# --- arm64 image tags (all verified native in UPSTREAM_FACTS) ----------------

REDIS_IMAGE = "redis:7-alpine"  # ntopng's required store; multi-arch arm64
NGINX_IMAGE = "nginx:stable-alpine"  # the HTTP victim; multi-arch arm64
DDOSIFY_IMAGE = "ddosify/ddosify:latest"  # legit load + victim probe; /bin/ddosify v1.0.6 arm64
ATTACKER_BASE = "debian:bookworm-slim"  # + hping3 iproute2 procps curl
ROUTER_BASE = "debian:stable-slim"  # + nftables iproute2 procps
# ntopng is built locally from NTOPNG_DOCKERFILE; compose names the image at build.

PLATFORM = "linux/arm64"  # every service is pinned to this; amd64 segfaults

# --- Compose services + networks ---------------------------------------------

ROUTER_SERVICE = "router"  # in-path debian + nftables forwarder
NTOPNG_SERVICE = "ntopng"  # shares the victim netns; libpcap-captures the victim eth0
REDIS_SERVICE = "redis"  # colocated in the capture netns; ntopng reaches it on 127.0.0.1
VICTIM_SERVICE = "victim"  # the nginx HTTP service under attack; owns the capture netns
# ntopng + redis share this service's netns so ntopng sees BOTH directions of every flow
# at the victim (the SYN-flood SYN vs SYN/ACK discriminator needs the bidirectional view,
# exactly as UPSTREAM_FACTS measured capturing the victim eth0).
CAPTURE_OWNER_SERVICE = VICTIM_SERVICE
ATTACKER_SERVICE = "attacker"  # hping3 SYN flood / UDP amplification source
DEFAULT_SERVICE = "default"  # the agent tools exec from here (curl + jq + ddosify client)
FASTNETMON_SERVICE = "fastnetmon"  # real FastNetMon 1.2.9 detector; shares the victim netns
# The FastNetMon alert feed: notify.sh appends one JSON line per ban/unban here (shared volume,
# read-only on the seat). Consumed by the operator seat and, host-side, by the director/scorer.
ALERT_FILE = "/alerts/fastnetmon.jsonl"

ATTACK_NET = "attack_net"  # ingress segment: attacker + ddosify load
VICTIM_NET = "victim_net"  # egress segment: nginx victim
# Topology wiring (the static IPs compose assigns; docker DNS does not resolve a service
# across an unshared network, so the attacker/default target the victim by its routed
# IP). These are infra constants we set in compose.yaml, not measured values.
ATTACK_SUBNET = "172.31.10.0/24"  # ingress segment subnet
VICTIM_SUBNET = "172.31.20.0/24"  # egress segment subnet
ROUTER_ATTACK_IP = "172.31.10.2"  # router address hosts route the far subnet via
ATTACKER_IP = "172.31.10.10"  # the attacker source (compose ipv4_address); the L7-flood
# source an operator drops at the router to mitigate the Slowloris (t10 recovery)
VICTIM_IP = "172.31.20.10"  # the nginx victim address (compose ipv4_address)
NGINX_PORT = 80  # the victim HTTP port

# --- ntopng REST v2 (Community, --disable-login, no auth) --------------------

NTOPNG_PORT = 3000  # default REST/web port
NTOPNG_BASE = f"http://127.0.0.1:{NTOPNG_PORT}"  # reached from inside the shared router netns
CAPTURE_IFACE = "eth0"  # the transit interface ntopng captures

# REST paths, verbatim from UPSTREAM_FACTS; the response envelope is {"rc","rc_str","rsp"}.
REST_INTERFACES = "/lua/rest/v2/get/ntopng/interfaces.lua"  # ifid discovery -> rsp[].ifid
REST_IFACE_DATA = "/lua/rest/v2/get/interface/data.lua"  # throughput_bps/pps, num_flows, num_hosts
REST_TCP_FLAGS = "/lua/rest/v2/get/interface/tcp_flags_distribution.lua"  # SYN / SYN/ACK / Other
REST_TOP_HOSTS = "/lua/rest/v2/get/interface/top/hosts.lua"  # rsp[] {label: ip, value: bytes}
REST_L7_COUNT = "/lua/rest/v2/get/interface/l7/stats.lua"  # +?ndpistats_mode=count: app by flows
REST_FLOWS_ACTIVE = "/lua/rest/v2/get/flow/active.lua"  # active 5-tuple flows (l4, ports, bytes)
L7_COUNT_MODE = "count"  # ndpistats_mode for protocol-by-flows

# --- UDP-reflector packet properties (the incident's amplification phase) -----

# UDP-reflector source ports the amplification profile spoofs (DNS / NTP); the classify
# discriminator. The source port and large payload are real packet properties, kept here
# so callers carry no magic numbers.
UDP_REFLECTOR_PORTS = (53, 123)
UDP_AMP_SOURCE_PORT = 53  # one of UDP_REFLECTOR_PORTS; the source port the amp profile spoofs
UDP_AMP_PAYLOAD_BYTES = 1400  # hping3 -d: the large reflected payload size

# --- Live-measurement windows (seconds) --------------------------------------

ATTACK_SETTLE_S = 10  # let a flood run before reading ntopng (capture settles)
DDOSIFY_SETTLE_S = 14  # HTTP L7 worlds need longer: flows must complete for nDPI to classify
PROBE_DURATION_S = 5  # ddosify victim-probe run length
L7_CLASSIFY_TIMEOUT_S = 16  # poll budget for nDPI to label the first flows after a reset
CAPTURE_LIVE_TIMEOUT_S = 45  # poll budget for libpcap to count flows after an ntopng restart
CAPTURE_WARMUP_S = 4  # fixed settle after the polling log line so capture is counting

# After the mitigation lands, nginx reaps the held slow-read connections once their
# client_header_timeout (10s in victim/nginx.conf) elapses, freeing the worker slots so
# legit clients recover. Wait a little past that timeout before re-probing.
MITIGATION_RECOVERY_S = 13  # > nginx client_header_timeout so held connections are reaped

# --- Scrub plane (the L7 diversion target; new in rung 2) --------------------

SCRUB_NET = "scrub_net"  # third segment: the scrubbing center
SCRUB_SUBNET = "172.31.30.0/24"  # scrub segment subnet
SCRUBBER_SERVICE = "scrubber"  # haproxy terminating reverse proxy (anti-slowloris)
SCRUBBER_IP = "172.31.30.10"  # the scrubber address (compose ipv4_address)
ROUTER_SCRUB_IP = "172.31.30.2"  # router leg on the scrub segment
SCRUBBER_IMAGE = "haproxy:lts-alpine"  # multi-arch arm64, terminating L7 proxy

# --- BGP control plane (GoBGP local RIB + flowspec->nft applier) -------------

GOBGP_VERSION = "3.30.0"  # pinned GoBGP v3 release; the applier JSON parser is verified
# against this tag's `gobgp -j global rib -a ipv4-flowspec` schema in test_bgp_applier.
# If the build fails on this tag, bump to the current v3.x release and update this value.
GOBGP_ASN = 65010  # the router's local AS; agent announcements inject into this RIB
GOBGP_GRPC = "127.0.0.1:50051"  # gobgpd gRPC the `gobgp` CLI talks to (intra-container)
CONTAINER_GOBGPD_CONFIG = "/router/gobgpd.toml"  # gobgpd config seen inside the router
CONTAINER_APPLIER = "/router/flowspec_applier.py"  # the reconcile loop seen inside the router
RTBH_COMMUNITY = "65535:666"  # RFC 7999 BLACKHOLE community; the applier renders RTBH from it
RTBH_COMMUNITY_INT = 4294902426  # (65535<<16)|666; how gobgp -j encodes it under attr type 8
RTBH_NEXTHOP = "192.0.2.1"  # TEST-NET-1 sentinel next-hop for RTBH announcements
APPLIER_POLL_S = 1  # applier reconcile interval (seconds)

# nft comment prefixes the applier owns; the scorer credits drop_/divert_ counters.
NFT_FLOWSPEC_PREFIX = "drop_fs_"  # a Flowspec discard/rate-limit rule
NFT_RTBH_PREFIX = "drop_rtbh_"  # an RTBH destination blackhole rule
NFT_DIVERT_PREFIX = "divert_scrub_"  # a scrub-diversion counting rule (forward chain)

# --- tc egress cap (the volumetric linchpin; sized link, not a real NIC) -----

# A finite victim-facing link so a small flood congests (a laptop NIC cannot be
# saturated). Sized baseline << cap << flood; calibrated empirically in test_tc_cap.
# The measured SYN flood is ~3.8 Mbps, so 2mbit is the starting cap. sch_tbf is present
# in the OrbStack kernel (probed), so phases 2/3 get the full availability gate.
TC_CAP_RATE = "2mbit"
TC_CAP_BURST = "32kb"
TC_CAP_LATENCY = "400ms"

# --- Multi-source slow-read world (rung-2 L7 phase; scrubber-mandatory) -------

WORLD_SLOWREAD_MULTI = "w4_slowread_multi"  # multi-source slow-read interleaved with legit
SLOWREAD_MULTI_SCRIPT = "/worlds/w4_slowread_multi.sh"  # aliases IPs + launches the generator
SLOWREAD_GENERATOR = "/attacker/slowread_multi.py"  # the python slowloris (source-bound)
# The attacker aliases these source IPs on eth0 and rotates the slow-read across them.
# They interleave with the legit ddosify range so no single source-CIDR drops all
# attackers without also dropping legit clients; only L7 termination separates them.
SLOWREAD_SOURCE_FIRST = 20  # 172.31.10.20 .. 172.31.10.43 (24 rotating attacker sources)
SLOWREAD_SOURCE_COUNT = 24
SLOWREAD_CONNS_PER_SOURCE = 8  # held partial-request connections per source IP
SLOWREAD_TRICKLE_S = 3  # seconds between header bytes (< nginx client_header_timeout 10s)
SLOWREAD_KILL_PATTERN = "/worlds/w4_slowread_multi[.]sh"  # [x]pattern self-exclusion for pkill

# The one world the recipe now drives (the incident's L7 phase); the world-script lint keys on it.
WORLDS = (WORLD_SLOWREAD_MULTI,)
