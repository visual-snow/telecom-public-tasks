FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    frr frr-pythontools frr-snmp iproute2 iputils-ping traceroute procps \
    openssh-server snmp snmpd rsyslog zabbix-agent \
    && rm -rf /var/lib/apt/lists/* \
    # The unprivileged zabbix user tails the rsyslog-written FRR log.
    && chmod 755 /var/log/frr
RUN useradd -m -s /bin/bash -G frrvty,frr noc && mkdir -p /home/noc/.ssh
COPY config/ssh/noc_ed25519.pub /home/noc/.ssh/authorized_keys
RUN chown -R noc:noc /home/noc/.ssh && chmod 700 /home/noc/.ssh \
    && chmod 600 /home/noc/.ssh/authorized_keys
# The world-controller reaches routers as root with the harness key; the noc
# seat key stays unprivileged and /root/.ssh is unreadable to the agent.
COPY config/ssh/harness_ed25519.pub /root/.ssh/authorized_keys
RUN chmod 700 /root/.ssh && chmod 600 /root/.ssh/authorized_keys
CMD ["sleep", "infinity"]
