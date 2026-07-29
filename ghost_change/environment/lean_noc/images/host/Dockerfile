FROM nicolaka/netshoot:latest
RUN apk add --no-cache openssh openssh-server bash jq
# ping is already setuid; traceroute needs the same raw-socket privilege for
# the unprivileged noc seat.
RUN chmod u+s /usr/bin/traceroute
RUN ssh-keygen -A && adduser -D noc && passwd -u noc
COPY config/ssh/noc_ed25519.pub /home/noc/.ssh/authorized_keys
RUN chown -R noc:noc /home/noc/.ssh && chmod 700 /home/noc/.ssh \
    && chmod 600 /home/noc/.ssh/authorized_keys
COPY images/host/seat/creds.env images/host/seat/README.md /root/
CMD ["sh", "-c", "/usr/sbin/sshd && sleep infinity"]
