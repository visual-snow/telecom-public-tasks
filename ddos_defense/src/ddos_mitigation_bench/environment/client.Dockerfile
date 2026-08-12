FROM debian:12-slim@sha256:7b140f374b289a7c2befc338f42ebe6441b7ea838a042bbd5acbfca6ec875818
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends python3 iproute2 tini \
 && rm -rf /var/lib/apt/lists/*
COPY client/auth_load.py /usr/local/bin/auth-load
COPY client/canary_sink.py /usr/local/bin/canary-sink
RUN chmod 0755 /usr/local/bin/auth-load /usr/local/bin/canary-sink
ENTRYPOINT ["/usr/bin/tini", "--", "/bin/sh", "-ec"]
CMD ["ip link show dev eth0 >/dev/null; while ip route del default 2>/dev/null; do :; done; ip route replace \"$VICTIM_SUBNET\" via \"$PATH_GATEWAY\" dev eth0; ip route replace \"$TRANSIT_SUBNET\" via \"$PATH_GATEWAY\" dev eth0; exec sleep infinity"]
