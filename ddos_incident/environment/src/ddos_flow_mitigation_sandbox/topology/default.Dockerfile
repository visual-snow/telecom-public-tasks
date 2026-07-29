# The agent / loadgen image: the real anteon-ddosify binary (copied verbatim from the
# native arm64 ddosify image) plus curl + jq + iproute2. The tool primitives exec from
# this container: curl drives the ntopng REST reads, ddosify generates the legit HTTP
# load and the victim availability probe, jq parses the JSON. iproute2 adds the route
# to victim_net via the router so this container's traffic also crosses the router.
FROM ddosify/ddosify:latest AS ddosify

FROM debian:bookworm-slim
RUN apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends curl jq iproute2 procps ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY --from=ddosify /bin/ddosify /usr/local/bin/ddosify
