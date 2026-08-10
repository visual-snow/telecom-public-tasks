#!/bin/bash
# Seat-side service verifier: the same round-trip the hidden probe measures,
# run gently (5 pings / 10 s) from inside the UE's network namespace, and
# published to the seat volume for the commissioning board. The UPF's N3
# packet counters do not increment in Open5GS 2.6.4, so a real round-trip is
# the only truthful "traffic flows" signal at this version.
set -u

OUT=/var/seat/verify.json
while true; do
    dst=$(getent hosts iperf3-server | cut -d' ' -f1)
    if ip link show uesimtun0 >/dev/null 2>&1 && [ -n "$dst" ]; then
        stats=$(ping -I uesimtun0 -c 5 -i 0.2 -W 1 "$dst" 2>/dev/null | tail -2)
        loss=$(printf '%s' "$stats" | grep -o '[0-9]*% packet loss' | tr -dc 0-9)
        rtt=$(printf '%s' "$stats" | grep -E '^(rtt|round-trip)' | cut -d/ -f5)
        if [ -n "$rtt" ]; then
            printf '{"up": true, "rtt_ms": %s, "loss_pct": %s}\n' "$rtt" "${loss:-0}" > "$OUT.tmp"
        else
            printf '{"up": false}\n' > "$OUT.tmp"
        fi
    else
        printf '{"up": false}\n' > "$OUT.tmp"
    fi
    mv "$OUT.tmp" "$OUT"
    sleep 10
done
