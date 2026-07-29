# The attacker image (the TReX contract swap): real hping3 on native arm64, plus
# iproute2/procps/curl (debian:bookworm-slim lacks ip, pkill, curl per UPSTREAM_FACTS).
# hping3 emits the real SYN flood (W1) and UDP amplification (W2) packets; ntopng
# captures them on the router transit. Needs NET_RAW/NET_ADMIN (set in compose).
#
# slowhttptest (the canonical Slowloris / slow-HTTP DoS OSS tool, Debian 1.8.2, arm64
# native) emits the W1b connection-holding L7 flood that genuinely exhausts the victim's
# nginx worker_connections so t10 degrade -> mitigate -> recover is a real measured
# transition (UPSTREAM_FACTS "connection-completing / HTTP-level flood" option). A real
# named DoS binary, not a hand-rolled connection loop.
FROM debian:bookworm-slim
RUN apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends hping3 slowhttptest iproute2 procps curl python3 \
 && rm -rf /var/lib/apt/lists/*
