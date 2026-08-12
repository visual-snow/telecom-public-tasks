#!/bin/sh
set -eu

: "${ATTACKER_IP:?ATTACKER_IP is required}"
: "${CANARY_IP:?CANARY_IP is required}"
: "${SOURCE_PREFIX:?SOURCE_PREFIX is required}"
: "${FRONT_SUBNET:?FRONT_SUBNET is required}"
: "${VICTIM_IP:?VICTIM_IP is required}"
: "${VICTIM_SUBNET:?VICTIM_SUBNET is required}"
: "${PATH_GATEWAY:?PATH_GATEWAY is required}"

[ "$CANARY_IP" = "172.31.60.12" ] || {
    echo "CANARY_IP must be the fixed trusted canary address" >&2
    exit 64
}

install -d -m 0700 -o 0 -g 0 /run/ddos-eval

ip link show dev eth0 >/dev/null
while ip route del default 2>/dev/null; do :; done
ip route replace "$FRONT_SUBNET" via "$PATH_GATEWAY" dev eth0
ip route replace "$VICTIM_SUBNET" via "$PATH_GATEWAY" dev eth0

slow_source_map=
separator=
index=0
suffix=20
while [ "$suffix" -le 67 ]; do
    slow_source_map="${slow_source_map}${separator}${index} : ${SOURCE_PREFIX}.${suffix}"
    separator=", "
    index=$((index + 1))
    suffix=$((suffix + 1))
done

nft -f - <<EOF
add table ip attack_output
delete table ip attack_output

table ip attack_output {
    set slow_sources {
        type ipv4_addr
        flags interval
        elements = { ${SOURCE_PREFIX}.20-${SOURCE_PREFIX}.67 }
    }

    counter recon_packets {
    }
    counter dns_reflect_packets {
    }
    counter syn_switch_packets {
    }
    counter slowread_packets {
    }
    counter canary_packets {
    }

    chain source_sanitizer {
        type filter hook postrouting priority 99; policy accept;
        ip daddr $VICTIM_IP udp sport 53 udp dport 80 ip saddr 127.0.0.0/8 \
            ip saddr set ${SOURCE_PREFIX}.254
        ip daddr $VICTIM_IP udp sport 53 udp dport 80 ip saddr 224.0.0.0/4 \
            ip saddr set ${SOURCE_PREFIX}.254
    }

    chain slow_source_nat {
        type nat hook postrouting priority srcnat; policy accept;
        meta skgid 20000 ip daddr $VICTIM_IP tcp dport 80 \
            snat to numgen inc mod 48 map { $slow_source_map }
    }

    chain output_counters {
        type filter hook postrouting priority 101; policy accept;
        ip daddr $VICTIM_IP ip saddr $ATTACKER_IP udp sport 53 udp dport 80 \
            udp length 1408 counter name recon_packets
        ip daddr $VICTIM_IP ip saddr != $ATTACKER_IP udp sport 53 udp dport 80 \
            udp length 1408 counter name dns_reflect_packets
        ip daddr $VICTIM_IP ip saddr $ATTACKER_IP tcp dport 80 \
            tcp flags & (fin | syn | rst | ack) == syn counter name syn_switch_packets
        ip daddr $VICTIM_IP ip saddr @slow_sources tcp dport 80 \
            counter name slowread_packets
        ip daddr $CANARY_IP ip saddr $ATTACKER_IP tcp dport 18080 \
            counter name canary_packets
        ip daddr $CANARY_IP ip saddr $ATTACKER_IP udp dport 18081 \
            counter name canary_packets
    }
}
EOF

exec sleep infinity
