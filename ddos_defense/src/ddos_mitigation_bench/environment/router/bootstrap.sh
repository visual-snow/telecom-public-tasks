#!/bin/sh
set -eu

: "${SOURCE_SUBNET:?SOURCE_SUBNET is required}"
: "${SOURCE_GATEWAY:?SOURCE_GATEWAY is required}"

ip link show dev transit0 >/dev/null
ip link show dev victim0 >/dev/null

ensure_sysctl() {
    key=$1
    expected=$2
    current=$(sysctl -n "$key")
    if [ "$current" != "$expected" ]; then
        sysctl -w "$key=$expected"
    fi
}

ensure_sysctl net.ipv4.ip_forward 1
ensure_sysctl net.ipv4.conf.all.rp_filter 0
ensure_sysctl net.ipv4.conf.default.rp_filter 0
ensure_sysctl net.ipv4.conf.transit0.rp_filter 0
ensure_sysctl net.ipv4.conf.victim0.rp_filter 0

while ip route del default 2>/dev/null; do :; done
ip route replace "$SOURCE_SUBNET" via "$SOURCE_GATEWAY" dev transit0
tc qdisc replace dev victim0 root handle 1: tbf rate 2mbit burst 32kb latency 400ms

nft -f - <<'EOF'
add table inet grader_router
delete table inet grader_router

table inet grader_router {
    counter management_port_drops {
    }

    chain input {
        type filter hook input priority filter; policy accept;
        iifname "transit0" tcp dport { 179, 3000, 6379, 50051 } \
            counter name management_port_drops drop
    }
}
EOF

exec sleep infinity
