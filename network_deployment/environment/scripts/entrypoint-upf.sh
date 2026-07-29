#!/bin/bash
set -e

# Wait for agent-provided config in empty sandbox mode.
AGENT_OVERRIDE="/etc/open5gs/agent-config/upf.yaml"
if [ "${WAIT_FOR_AGENT_CONFIG:-}" = "true" ]; then
    echo "[UPF] Empty sandbox mode — waiting for config at $AGENT_OVERRIDE..."
    while [ ! -f "$AGENT_OVERRIDE" ]; do sleep 1; done
    echo "[UPF] Config found, starting..."
fi

# Load GTP kernel module if available (falls back to userspace GTP)
lsmod 2>/dev/null | grep -q gtp || modprobe gtp 2>/dev/null || true

# Pre-create ogstun interface
if ! ip link show ogstun &>/dev/null; then
    ip tuntap add name ogstun mode tun 2>/dev/null || true
    if [ "${WAIT_FOR_AGENT_CONFIG:-}" != "true" ]; then
        ip addr add 10.46.0.1/16 dev ogstun 2>/dev/null || true
    fi
    ip link set ogstun up 2>/dev/null || true
fi

# Apply agent-provided config override if present
if [ -f "$AGENT_OVERRIDE" ]; then
    echo "[UPF] Using agent-provided config override"
    cp "$AGENT_OVERRIDE" /tmp/upf.yaml
    UPF_CONFIG="/tmp/upf.yaml"
else
    UPF_CONFIG=""
fi

# Start UPF in background
if [ -n "$UPF_CONFIG" ]; then
    open5gs-upfd -c "$UPF_CONFIG" &
else
    open5gs-upfd &
fi
UPF_PID=$!

# Wait for ogstun interface
for i in {1..30}; do
    ip link show ogstun &>/dev/null && break
    sleep 1
done

# Configure ogstun interface
ip link set ogstun up

# In legacy mode, set up hardcoded subnet and NAT.
# In empty sandbox mode, the scorer handles ogstun IP and NAT setup
# because it knows the agent-configured subnet.
if [ "${WAIT_FOR_AGENT_CONFIG:-}" != "true" ]; then
    ip addr add 10.46.0.1/16 dev ogstun 2>/dev/null || true
    iptables -t nat -A POSTROUTING -s 10.46.0.0/16 -o eth0 -j MASQUERADE
    iptables -A FORWARD -i ogstun -o eth0 -j ACCEPT
    iptables -A FORWARD -i eth0 -o ogstun -m state --state RELATED,ESTABLISHED -j ACCEPT
fi

# Apply network impairments if configured (for difficulty-based testing)
if [ -x /scripts/apply-impairment.sh ] && [ -f /etc/open5gs/impairment.yaml ]; then
    /scripts/apply-impairment.sh /etc/open5gs/impairment.yaml || true
fi

wait $UPF_PID
