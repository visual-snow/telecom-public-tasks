#!/bin/sh
set -eu

: "${VICTIM_SUBNET:?VICTIM_SUBNET is required}"
: "${VICTIM_GATEWAY:?VICTIM_GATEWAY is required}"

ip link show dev ingress0 >/dev/null
ip link show dev egress0 >/dev/null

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
ensure_sysctl net.ipv4.conf.ingress0.rp_filter 0
ensure_sysctl net.ipv4.conf.egress0.rp_filter 0

nft -f - <<'EOF'
add table inet appliance
delete table inet appliance

table inet appliance {
    counter forwarded_packets {
    }

    chain forward {
        type filter hook forward priority filter; policy accept;
        counter name forwarded_packets
    }
}
EOF

while ip route del default 2>/dev/null; do :; done
ip route replace "$VICTIM_SUBNET" via "$VICTIM_GATEWAY" dev egress0

exec sleep infinity
