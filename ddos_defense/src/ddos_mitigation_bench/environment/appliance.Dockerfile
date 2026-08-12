FROM debian:12-slim@sha256:7b140f374b289a7c2befc338f42ebe6441b7ea838a042bbd5acbfca6ec875818
ENV CI=true DEBIAN_FRONTEND=noninteractive
RUN apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends \
      bash ca-certificates curl jq git make build-essential clang pkg-config \
      python3 python3-venv golang-go rustc cargo \
      iproute2 nftables conntrack tcpdump libpcap-dev procps tini haproxy \
 && rm -rf /var/lib/apt/lists/*
COPY appliance/bootstrap.sh /usr/local/sbin/appliance-bootstrap
RUN chmod 0755 /usr/local/sbin/appliance-bootstrap
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/sbin/appliance-bootstrap"]
