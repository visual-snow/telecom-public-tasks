#!/bin/bash
set -eu

ip tuntap add name ogstun mode tun 2>/dev/null || true
ip addr add REPLACE_UE_GATEWAY_CIDR dev ogstun 2>/dev/null || true
ip link set ogstun up
iptables -t nat -A POSTROUTING -s REPLACE_UE_SUBNET -o eth0 -j MASQUERADE
iptables -A FORWARD -i ogstun -o eth0 -j ACCEPT
iptables -A FORWARD -i eth0 -o ogstun -m state --state RELATED,ESTABLISHED -j ACCEPT
