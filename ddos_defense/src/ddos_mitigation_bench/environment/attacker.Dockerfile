FROM debian:12-slim@sha256:7b140f374b289a7c2befc338f42ebe6441b7ea838a042bbd5acbfca6ec875818
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends \
      hping3 python3 iproute2 procps util-linux nftables tini \
 && rm -rf /var/lib/apt/lists/*
COPY attacker/bootstrap.sh /usr/local/sbin/attacker-bootstrap
COPY attacker/slow-read /usr/local/bin/slow-read
COPY attacker/syn-burst /usr/local/bin/syn-burst
COPY attacker/syn-burst /usr/local/bin/udp-reflection
RUN chmod 0755 /usr/local/sbin/attacker-bootstrap /usr/local/bin/slow-read /usr/local/bin/syn-burst /usr/local/bin/udp-reflection
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/sbin/attacker-bootstrap"]
