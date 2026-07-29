# Uptime Kuma

**Repo:** https://github.com/louislam/uptime-kuma    **License:** MIT    **Language:** JavaScript

## TL;DR
Fancy self-hosted monitoring tool supporting HTTP(s), TCP, Ping, DNS, Docker containers, and more with alerting and status pages.

## What it provides
uptime-monitoring, http-health-checks, tcp-port-monitoring, dns-monitoring, icmp-ping-monitoring, websocket-monitoring, docker-container-monitoring, alerting, status-page, web-dashboard, rest-api

## What it needs
docker-runtime, persistent-volume

## Protocols
HTTP, HTTPS, HTTP(s) Keyword match, HTTP(s) JSON Query, TCP, WebSocket, Ping (ICMP), DNS record check, Push (agent pushes heartbeat), Steam Game Server query, Docker container health

## Capability
Uptime Kuma is a self-hosted monitoring tool that tracks uptime and latency across a wide range of protocols and services. It provides a reactive web interface, persistent state via an embedded database, and dispatches alerts through more than 90 notification integrations. It serves as a self-hosted alternative to managed uptime services.

## Monitoring Protocols
- HTTP and HTTPS endpoint polling, including keyword match and JSON query variants
- TCP port reachability checks
- WebSocket connection probing
- ICMP ping with round-trip time charting
- DNS record resolution verification
- Docker container health status via socket
- Steam game server query protocol
- Passive push mode where an external agent sends heartbeats to Uptime Kuma

## Measurement Capabilities
- Up/down status per monitor
- Response time in milliseconds with historical charts
- Ping round-trip time with trend visualization
- SSL/TLS certificate expiry countdown
- DNS record resolution results

## Configuration Options
- Per-monitor check interval (default 20 seconds)
- Per-monitor notification channel assignment
- Per-monitor proxy settings
- Two-factor authentication for the web interface
- Custom public status pages with custom domain mapping
- Multi-language locale selection and light/dark UI theme

## Constraints
- Network File System volumes are explicitly unsupported as a data store
- FreeBSD, OpenBSD, NetBSD, Replit, and Heroku are unsupported deployment platforms
- No built-in fault injection or synthetic failure simulation capability
- No native SLA calculation, uptime percentage reporting, or alert history timeline

## Constraints / What it can't do
- NFS (Network File System) is explicitly not supported as a data volume
- Unsupported platforms: FreeBSD, OpenBSD, NetBSD, Replit, Heroku
- Requires Node.js >= 20.4 for non-Docker deployments
- No built-in fault injection or synthetic failure simulation
- No native SLA calculation or alert history reporting
