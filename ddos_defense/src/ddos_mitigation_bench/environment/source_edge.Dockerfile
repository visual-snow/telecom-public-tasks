FROM debian:12-slim@sha256:7b140f374b289a7c2befc338f42ebe6441b7ea838a042bbd5acbfca6ec875818
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends iproute2 nftables procps tini \
 && rm -rf /var/lib/apt/lists/*
COPY source_edge/bootstrap.sh /usr/local/sbin/source-edge-bootstrap
RUN chmod 0755 /usr/local/sbin/source-edge-bootstrap
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/sbin/source-edge-bootstrap"]
