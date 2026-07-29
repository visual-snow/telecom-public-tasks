#!/bin/bash
# gNB entrypoint — bash stays PID 1, nr-gnb runs as restartable child.
set -u

BASE_CONFIG="/etc/ueransim/gnb.yaml"
AGENT_OVERRIDE="/etc/open5gs/agent-config/gnb.yaml"
CONFIG_FILE="/tmp/gnb.yaml"

# --- wait for config in empty sandbox mode ---
if [ "${WAIT_FOR_AGENT_CONFIG:-}" = "true" ]; then
    echo "[gNB] Empty sandbox mode — waiting for config at $AGENT_OVERRIDE..."
    while [ ! -f "$AGENT_OVERRIDE" ]; do sleep 1; done
    echo "[gNB] Config found, starting..."
    CONFIG_SRC="$AGENT_OVERRIDE"
else
    CONFIG_SRC="$BASE_CONFIG"
fi

# --- one-time setup ---
cp "$CONFIG_SRC" "$CONFIG_FILE"

echo "Waiting for AMF hostname to be resolvable..."
until getent hosts amf > /dev/null 2>&1; do sleep 1; done

AMF_IP=$(getent hosts amf | awk '{print $1}')
echo "Resolved AMF hostname to: $AMF_IP"

MY_IP=$(ip addr show eth0 2>/dev/null | grep 'inet ' | awk '{print $2}' | cut -d/ -f1)
if [ -z "$MY_IP" ]; then
    MY_IP=$(ip addr | grep 'inet ' | grep -v '127.0.0.1' | head -1 | awk '{print $2}' | cut -d/ -f1)
fi
echo "Container IP: $MY_IP"

sed -i "s/linkIp: 0.0.0.0/linkIp: $MY_IP/" "$CONFIG_FILE"
sed -i "s/ngapIp: 0.0.0.0/ngapIp: $MY_IP/" "$CONFIG_FILE"
sed -i "s/gtpIp: 0.0.0.0/gtpIp: $MY_IP/" "$CONFIG_FILE"
sed -i "s/address: amf/address: $AMF_IP/" "$CONFIG_FILE"

echo "=== Pre-flight diagnostics ==="
[ -c /dev/net/tun ] && echo "  /dev/net/tun: OK" || echo "  /dev/net/tun: NOT accessible"
[ "$(cat /proc/sys/net/ipv4/ip_forward)" = "1" ] && echo "  IP forwarding: enabled" || echo "  IP forwarding: disabled"

echo "Config updated:"
cat "$CONFIG_FILE"

# --- clean shutdown ---
cleanup() { kill "$GNB_PID" 2>/dev/null; wait "$GNB_PID" 2>/dev/null; exit 0; }
trap cleanup SIGTERM SIGINT

# --- restart loop ---
while true; do
    /ueransim/nr-gnb -c "$CONFIG_FILE" &
    GNB_PID=$!
    wait "$GNB_PID"
    echo "nr-gnb exited (pid $GNB_PID), restarting in 1s..."
    sleep 1
done
