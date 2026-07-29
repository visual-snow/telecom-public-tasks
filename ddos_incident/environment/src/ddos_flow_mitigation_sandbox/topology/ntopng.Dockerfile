# Real ntopng, built for arm64 from ntop's Raspberry Pi (arm64) apt repo.
FROM debian:bookworm-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends wget gnupg ca-certificates \
 && wget -q https://packages.ntop.org/RaspberryPI/apt-ntop.deb \
 && apt-get install -y ./apt-ntop.deb \
 && apt-get update \
 && apt-get install -y --no-install-recommends ntopng \
 && rm -rf /var/lib/apt/lists/* apt-ntop.deb
