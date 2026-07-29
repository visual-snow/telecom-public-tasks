# The in-path router image (the VyOS contract swap): debian + real nftables, plus the
# rung-2 control plane. A golang build stage compiles the pinned GoBGP v3 (pure Go, arm64
# native); the runtime image carries the gobgp/gobgpd binaries, conntrack (for the divert
# flush), and python3 (the flowspec->nft reconcile applier). nft still enforces every drop
# and owns every counter with the same nft -c / nft -f workflow; gobgp only holds the
# announcements. arm64-native (nft v1.1.x). Needs privileged/NET_ADMIN.
ARG GOBGP_VERSION=3.30.0

FROM golang:1-bookworm AS gobgp
ARG GOBGP_VERSION
RUN go install github.com/osrg/gobgp/v3/cmd/gobgp@v${GOBGP_VERSION} \
 && go install github.com/osrg/gobgp/v3/cmd/gobgpd@v${GOBGP_VERSION}

FROM debian:stable-slim
RUN apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends \
      nftables iproute2 procps conntrack python3 \
 && rm -rf /var/lib/apt/lists/*
COPY --from=gobgp /go/bin/gobgp /usr/local/bin/gobgp
COPY --from=gobgp /go/bin/gobgpd /usr/local/bin/gobgpd
