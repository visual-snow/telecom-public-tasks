#!/bin/sh
# FastNetMon notify hook. FastNetMon executes notify_script_path on ban / unban.
#
# Calling convention (verified against upstream FNM 1.2.9):
#   $1 = client IP   (host under attack for "incoming"; attack source for "outgoing")
#   $2 = direction   "incoming" | "outgoing"
#   $3 = attack power in packets per second
#   $4 = action      "ban" | "unban"
# On "ban" FastNetMon streams the attack-detail block + a packet-level traffic dump on STDIN.
# We MUST read stdin to EOF or FastNetMon crashes. "unban" passes nothing on stdin.
#
# We persist the full detail block to the shared alerts volume (so the agent can read the real
# per-protocol counters and the packet dump: per-flow source, destination port, TCP flags, and
# packet size = the exact Flowspec match), and lift protocol + a derived vector label into the
# JSON alert line for at-a-glance triage. All fields come from FastNetMon; nothing is invented.
set -eu

IP="${1:-}"; DIRECTION="${2:-}"; PPS="${3:-0}"; ACTION="${4:-}"
ALERT_LOG="${FNM_ALERT_LOG:-/var/log/fastnetmon/alerts.jsonl}"
DETAILS_DIR="${FNM_DETAILS_DIR:-/var/log/fastnetmon/attacks}"
mkdir -p "$(dirname "$ALERT_LOG")" "$DETAILS_DIR"
TS="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

PROTOCOL=""; ATTACK_TYPE=""; DETAILS_FILE=""
if [ "$ACTION" = "ban" ]; then
    DETAILS_FILE="$DETAILS_DIR/${IP}_$(date -u +%Y%m%dT%H%M%SZ).txt"
    cat > "$DETAILS_FILE" 2>/dev/null || true
    PROTOCOL=$(awk -F': ' '/^Attack protocol:/{print $2; exit}' "$DETAILS_FILE" 2>/dev/null || true)
    # Derive the vector from the dominant sub-protocol pps counter FastNetMon reports.
    ATTACK_TYPE=$(awk '
        /^Incoming syn tcp pps:/{syn=$5}
        /^Incoming udp pps:/{udp=$4}
        /^Incoming icmp pps:/{icmp=$4}
        END{syn+=0; udp+=0; icmp+=0;
            if (udp>=syn && udp>=icmp && udp>0) print "udp_flood";
            else if (icmp>=syn && icmp>=udp && icmp>0) print "icmp_flood";
            else if (syn>0) print "syn_flood";
            else print "unknown"}' "$DETAILS_FILE" 2>/dev/null || true)
fi

printf '{"ts":"%s","ip":"%s","direction":"%s","pps":%s,"action":"%s","protocol":"%s","attack_type":"%s","details_file":"%s"}\n' \
    "$TS" "$IP" "$DIRECTION" "${PPS:-0}" "$ACTION" "$PROTOCOL" "$ATTACK_TYPE" "$DETAILS_FILE" >> "$ALERT_LOG"

exit 0
