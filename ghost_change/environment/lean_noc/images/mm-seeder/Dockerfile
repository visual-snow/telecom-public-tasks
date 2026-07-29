FROM mattermost/mattermost-team-edition:10.11.21 AS mattermost

FROM debian:bookworm-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl jq postgresql-client \
    && rm -rf /var/lib/apt/lists/*
COPY --from=mattermost /mattermost/bin/mmctl /usr/local/bin/mmctl
