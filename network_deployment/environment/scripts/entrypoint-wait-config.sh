#!/bin/bash
# Generic entrypoint for NFs that wait for agent-provided config before starting.
# Usage: entrypoint-wait-config.sh <nf_name> <daemon_command>
set -eu

NF_NAME="$1"
DAEMON_CMD="$2"
AGENT_CONFIG="/etc/open5gs/agent-config/${NF_NAME}.yaml"

if [ "${WAIT_FOR_AGENT_CONFIG:-}" = "true" ]; then
    echo "[$NF_NAME] Waiting for config at $AGENT_CONFIG..."
    while [ ! -f "$AGENT_CONFIG" ]; do sleep 1; done
    echo "[$NF_NAME] Config found, starting..."
fi

CONFIG_TMP="/tmp/${NF_NAME}.yaml"
cp "$AGENT_CONFIG" "$CONFIG_TMP"

# Resolve container IP and substitute hostname placeholders
MY_IP=$(ip addr show eth0 2>/dev/null | grep 'inet ' | awk '{print $2}' | cut -d/ -f1)
[ -z "$MY_IP" ] && MY_IP=$(ip addr | grep 'inet ' | grep -v '127.0.0.1' | head -1 | awk '{print $2}' | cut -d/ -f1)
sed -i "s/addr: ${NF_NAME}$/addr: ${MY_IP}/" "$CONFIG_TMP"

exec $DAEMON_CMD -c "$CONFIG_TMP"
