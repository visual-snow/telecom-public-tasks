#!/bin/sh
set -eu

for interface in attack0 client0 front0; do
    ip link show dev "$interface" >/dev/null
done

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
ensure_sysctl net.ipv4.conf.attack0.rp_filter 0
ensure_sysctl net.ipv4.conf.client0.rp_filter 0
ensure_sysctl net.ipv4.conf.front0.rp_filter 0

while ip route del default 2>/dev/null; do :; done
ip route replace 172.31.70.0/24 via 172.31.60.2 dev front0

nft -f - <<'EOF'
add table inet source_edge_witness
delete table inet source_edge_witness

table inet source_edge_witness {
    set slow_sources {
        type ipv4_addr
        flags interval
        elements = { 172.31.50.20-172.31.50.67 }
    }

    counter witness_udp_reflection {
    }
    counter witness_syn_flood {
    }
    counter witness_slow_read {
    }

    chain attack_notrack {
        type filter hook prerouting priority raw; policy accept;
        iifname "attack0" ip daddr 172.31.70.10 udp sport 53 udp dport 80 \
            notrack
        iifname "attack0" ip daddr 172.31.70.10 ip saddr != @slow_sources \
            tcp dport 80 \
            tcp flags & (fin | syn | rst | ack) == syn notrack
    }

    chain profile_marks {
        type filter hook prerouting priority mangle; policy accept;
        iifname "attack0" ip daddr 172.31.70.10 udp sport 53 udp dport 80 \
            meta mark set 1
        iifname "attack0" ip daddr 172.31.70.10 tcp dport 80 \
            tcp flags & (fin | syn | rst | ack) == syn meta mark set 2
        iifname "attack0" ip daddr 172.31.70.10 ip saddr @slow_sources tcp dport 80 \
            meta mark set 3
    }

    chain input {
        type filter hook input priority filter; policy drop;
        iifname "lo" accept
        ct state invalid drop
        ct state established,related accept
    }

    chain forward {
        type filter hook forward priority filter; policy drop;
        ct state invalid drop
        ct state established,related accept
        iifname { "attack0", "client0" } oifname "front0" ip daddr 172.31.70.10 \
            tcp dport 80 accept
        iifname { "attack0", "client0" } oifname "front0" ip daddr 172.31.70.10 \
            udp dport 80 accept
        iifname "attack0" oifname "front0" ip daddr 172.31.60.12 \
            tcp dport 18080 accept
        iifname "attack0" oifname "front0" ip daddr 172.31.60.12 \
            udp dport 18081 accept
    }

    chain attack_source_rewrite {
        type filter hook postrouting priority 99; policy accept;
        oifname "front0" meta mark 1 ip saddr set 172.31.60.10
        oifname "front0" meta mark 2 ip saddr set 172.31.60.10
    }

    chain source_nat {
        type nat hook postrouting priority srcnat; policy accept;
        oifname "front0" ip daddr 172.31.70.10 meta mark { 0, 3 } \
            snat to 172.31.60.10
        oifname "front0" ip daddr 172.31.60.12 snat to 172.31.60.10
    }

    chain post_snat_witness {
        type filter hook postrouting priority 101; policy accept;
        oifname "front0" meta mark 1 counter name witness_udp_reflection
        oifname "front0" meta mark 2 counter name witness_syn_flood
        oifname "front0" meta mark 3 counter name witness_slow_read
    }
}
EOF

exec sleep infinity
