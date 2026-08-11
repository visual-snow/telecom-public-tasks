FROM nicolaka/netshoot:latest
RUN apk add --no-cache openssh openssh-server bash jq
# ping is already setuid; traceroute needs the same raw-socket privilege for
# the unprivileged noc seat.
RUN chmod u+s /usr/bin/traceroute
RUN ssh-keygen -A && adduser -D noc && passwd -u noc
COPY config/ssh/noc_ed25519.pub /home/noc/.ssh/authorized_keys
COPY config/ssh/ssh_config /home/noc/.ssh/config
RUN chown -R noc:noc /home/noc/.ssh && chmod 700 /home/noc/.ssh \
    && chmod 600 /home/noc/.ssh/authorized_keys /home/noc/.ssh/config
COPY images/host/seat/creds.env images/host/seat/README.md /root/
COPY images/host/seat/creds.env images/host/seat/README.md /home/noc/
COPY images/host/seat/task /tmp/seat-task
RUN chown noc:noc /home/noc/creds.env /home/noc/README.md \
    && install -m 755 /tmp/seat-task /usr/local/bin/task \
    && rm /tmp/seat-task
CMD ["sh", "-c", "/usr/sbin/sshd && sleep infinity"]
