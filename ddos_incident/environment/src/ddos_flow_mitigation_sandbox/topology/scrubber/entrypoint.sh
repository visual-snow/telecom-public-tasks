#!/bin/sh
# Scrubber boot: pin both legs symmetric through the router so DNAT conntrack stays
# symmetric (the return leg to the .10.11 probe and the backend leg to the .20.10 victim
# both traverse the router), then exec the terminating reverse proxy. Fails loud.
set -e

ip route replace 172.31.10.0/24 via 172.31.30.2   # reach clients + the probe
ip route replace 172.31.20.0/24 via 172.31.30.2   # reach the nginx backend

echo "scrubber up: routes pinned via router, launching haproxy"
exec haproxy -f /haproxy.cfg
