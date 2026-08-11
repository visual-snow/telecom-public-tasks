FROM debian:12-slim@sha256:7b140f374b289a7c2befc338f42ebe6441b7ea838a042bbd5acbfca6ec875818
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends \
      nftables iproute2 conntrack procps tini \
 && rm -rf /var/lib/apt/lists/*
COPY router/bootstrap.sh /usr/local/sbin/router-bootstrap
RUN chmod 0755 /usr/local/sbin/router-bootstrap
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/sbin/router-bootstrap"]
