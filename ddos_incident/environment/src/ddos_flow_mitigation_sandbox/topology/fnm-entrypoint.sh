#!/bin/sh
# FastNetMon shares the ROUTER netns and must sniff the attack-ingress interface (the one
# facing the attacker subnet 172.31.10.0/24). It has to see the FULL attack rate at the edge,
# BEFORE the router's 2mbit tc cap toward the victim; sniffing the victim side would see only
# the post-cap trickle (~3000 pps for SYN, ~180 for large UDP), which no single pps threshold
# can catch. Interface names are not stable across boots (Docker assigns them out of compose
# order), so discover the attack interface by IP at start and write it into the config.
set -eu

IF=$(ip -o -4 addr show | awk '/172\.31\.10\./ {print $2; exit}')
if [ -z "$IF" ]; then
    echo "fnm-entrypoint: no attack-facing interface (172.31.10.x) in this netns" >&2
    exit 1
fi
# The config is a copied image layer, not a bind mount, so in-place edit is safe.
sed -i "s/^interfaces = .*/interfaces = $IF/" /etc/fastnetmon.conf
echo "fnm-entrypoint: sniffing $IF (attack ingress, pre-cap)"
exec fastnetmon --configuration_file /etc/fastnetmon.conf --log_to_console
