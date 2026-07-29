#!/bin/sh
# In-path router boot: enable IPv4 forwarding, relax reverse-path filtering so hping3
# --rand-source spoofed packets are forwarded and reach the capture (signed-off
# boundary #9), then commit the base forward ruleset (policy accept + a real counter).
# The drop rules are introduced later by the agent's mitigation apply; this entrypoint
# only stands up a clean forwarding router. Fails loud if any step fails.
set -e

sysctl -w net.ipv4.ip_forward=1

# Relax rp_filter on every interface so spoofed-source attack packets are forwarded
# (the dispersion ntopng must observe). all + default cover existing and future ifaces.
for f in /proc/sys/net/ipv4/conf/*/rp_filter; do
	echo 0 >"$f" 2>/dev/null || true
done

nft -f /router/base.nft

# Rung-2 control plane: the GoBGP speaker holds the agent's Flowspec/RTBH announcements,
# and the reconcile applier renders the RIB into nft forward-chain drops (~1s poll). Both
# run in the background as the router's long-lived processes; the setup steps above fail
# loud, but a transient applier tick must not kill the router, so it self-restarts inside
# its own loop. The tc egress cap is applied dynamically per volumetric phase (ops.tc_cap_set),
# not at boot, so the existing worlds keep their measured throughput.
gobgpd -f /router/gobgpd.toml >/var/log/gobgpd.log 2>&1 &
python3 /router/flowspec_applier.py >/var/log/applier.log 2>&1 &

echo "router up: ip_forward=1, rp_filter relaxed, base ruleset committed, gobgpd + applier running"
exec sleep infinity
