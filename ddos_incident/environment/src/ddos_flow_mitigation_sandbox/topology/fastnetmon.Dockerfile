# FastNetMon Community 1.2.9 - carrier-grade DDoS detector (GPLv2), native linux/arm64.
#
# Install path (verified on this Apple-Silicon / OrbStack host): the official
# installer_arm64 binary + `-install_community_edition`. Community edition is a PREBUILT
# arm64 binary package (no source build); it lands in /opt/fastnetmon-community/app/bin
# in ~10s. amd64 images segfault under the laptop QEMU, so this is pinned linux/arm64.
#
# CI=true is REQUIRED. Without it the installer blocks forever on an interactive
# "Please provide correct work email" prompt (loops on EOF in a non-tty). The maintainer's
# own src/Dockerfile sets ENV CI=true for exactly this reason.
#
# Dependency-light: redis_enabled=off in the config, so no external store is needed to run.
# Build:  docker build --platform linux/arm64 -f fastnetmon.Dockerfile -t ddos_flow_mitigation_sandbox-fastnetmon .
FROM debian:12

ENV CI=true

RUN apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends curl ca-certificates iproute2 gawk \
 && curl -sSL https://install.fastnetmon.com/installer_arm64 -o /tmp/installer \
 && chmod +x /tmp/installer \
 && /tmp/installer -install_community_edition </dev/null \
 && ln -s /opt/fastnetmon-community/app/bin/fastnetmon /usr/local/bin/fastnetmon \
 && ln -s /opt/fastnetmon-community/app/bin/fastnetmon_client /usr/local/bin/fastnetmon_client \
 && rm -rf /var/lib/apt/lists/* /tmp/installer

# Real 1.2.9 config with only the structural sandbox keys flipped (AF_PACKET on eth0,
# notify hook, usage-report off) + our JSON-alert notify hook. Attack-detail dirs must
# exist or the daemon logs an error on start.
COPY fastnetmon.conf /etc/fastnetmon.conf
COPY notify.sh /usr/local/bin/notify.sh
COPY fnm-entrypoint.sh /usr/local/bin/fnm-entrypoint.sh
# The monitored networks. Without this FastNetMon loads 0 subnets / 0 hosts and never counts
# an attack toward the victim (monitor_local_ip_addresses did not pick up the netns IP). The
# victim 172.31.20.10 lives in this /24, so per-host counters and the ban trigger work.
COPY networks_list /etc/networks_list
RUN chmod +x /usr/local/bin/notify.sh /usr/local/bin/fnm-entrypoint.sh \
 && mkdir -p /var/log/fastnetmon_attacks /var/log/fastnetmon

# Fail the build if the config is malformed.
RUN fastnetmon --configuration_file /etc/fastnetmon.conf --configuration_check

# Entrypoint discovers the attack-ingress interface (by IP) then execs the foreground daemon,
# logging to console so `docker logs` surfaces detections. Needs cap NET_RAW (+NET_ADMIN) at
# run time; joins the router netns to capture the attack at the edge, before the tc cap.
CMD ["/usr/local/bin/fnm-entrypoint.sh"]
