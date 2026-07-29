#!/bin/bash
# UE entrypoint — bash stays PID 1, nr-ue runs as restartable child.
set -u

BASE_CONFIG="/etc/ueransim/ue.yaml"
AGENT_OVERRIDE="/etc/open5gs/agent-config/ue.yaml"
CONFIG_FILE="/tmp/ue.yaml"

# --- one-time setup ---
echo "Installing network measurement tools..."
apt-get update -qq && apt-get install -y -qq iperf3 iputils-ping > /dev/null 2>&1 || true
echo "Network measurement tools ready"

# --- wait for config in empty sandbox mode ---
if [ "${WAIT_FOR_AGENT_CONFIG:-}" = "true" ]; then
    echo "[UE] Empty sandbox mode — waiting for config at $AGENT_OVERRIDE..."
    while [ ! -f "$AGENT_OVERRIDE" ]; do sleep 1; done
    echo "[UE] Config found, starting..."
    CONFIG_SRC="$AGENT_OVERRIDE"
else
    CONFIG_SRC="$BASE_CONFIG"
fi

cp "$CONFIG_SRC" "$CONFIG_FILE"

echo "Waiting for gNB hostname to be resolvable..."
until getent hosts gnb > /dev/null 2>&1; do sleep 1; done

GNB_IP=$(getent hosts gnb | awk '{print $1}')
echo "Resolved gNB hostname to: $GNB_IP"
sed -i "s/- gnb/- $GNB_IP/" "$CONFIG_FILE"

# --- clean shutdown ---
cleanup() { kill "$UE_PID" 2>/dev/null; wait "$UE_PID" 2>/dev/null; exit 0; }
trap cleanup SIGTERM SIGINT

# --- restart loop ---
while true; do
    /ueransim/nr-ue -c "$CONFIG_FILE" &
    UE_PID=$!
    wait "$UE_PID"
    echo "nr-ue exited (pid $UE_PID), restarting in 1s..."
    sleep 1
done
