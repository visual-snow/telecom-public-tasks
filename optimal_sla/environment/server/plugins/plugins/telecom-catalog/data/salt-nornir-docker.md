# salt-nornir-docker

**Repo:** https://github.com/dmulyalin/salt-nornir-docker    **License:** MIT    **Language:** Python

## TL;DR
Docker container running SaltStack Master, Salt-API, and Salt Proxy Minion with Nornir integration. Provides containerized network automation with NETCONF support via Nornir plugins.

## What it provides
salt-api, saltstack-master, nornir-execution-engine, netconf-client, event-driven-automation, config-mutation, ssh-automation, salt-proxy-minion, network-orchestration, multi-device-management

## What it needs
network-devices-or-simulators, device-inventory-config, salt-pillar-data, linux-host

## Protocols
SSH (Netmiko, Scrapli, NAPALM, PyATS), NETCONF (ncclient port 830, scrapli-netconf port 830), RESTCONF/HTTP (port 443, HTTPS transport), REST API (Salt-API HTTP on port 8001), CLI (salt command-line interface)

## Capability
This environment provides a self-contained SaltStack network automation platform with a Nornir Proxy Minion pre-wired to always-on Cisco DevNet sandbox devices covering IOS-XE, IOS-XR, and NX-OS. All control-plane services — master, REST API, and proxy — run together in a single container, making the stack immediately usable without manual installation or device provisioning.

## Management Protocols

- SSH connectivity via Netmiko, Scrapli, NAPALM, and PyATS drivers
- NETCONF via ncclient and scrapli-netconf
- RESTCONF over HTTPS transport
- REST API via Salt-API (CherryPy)
- CLI access via the salt command-line interface

## Operational Modes

- Full mode: master, API, and proxy all active simultaneously (default)
- Master-only mode: API and proxy disabled, master runs standalone
- Proxy-only mode: proxy connects to an external master

## Observability

- Proxy minion runtime statistics available through the CLI
- Full inventory inspection showing all managed hosts and their connection parameters
- Managed host enumeration and reachability checks
- Minion key management for verifying enrollment state

## Configuration

- SaltStack version, logging level, and proxy minion ID are all environment-variable controlled
- Master, API, and proxy processes can each be independently enabled or disabled at startup
- Nornir host inventory and connection options are defined in pillar files
- External authentication uses a shared-secret username and password

## Constraints

- Single-container design: no multi-node or multi-master clustering is supported
- Pillar changes require a full container restart; hot-reload is not available
- Salt-API runs without TLS by default; HTTPS requires manual reconfiguration
- Managed devices are external Cisco DevNet always-on sandboxes, so task execution depends on third-party network availability
- No built-in fault injection; misconfiguration and connectivity-loss scenarios must be simulated manually

## Constraints / What it can't do
- Single-container design — master, API, and proxy all run inside one container; no multi-node clustering
- Python 3.9.7 only — base image is fixed to python:3.9.7-slim-bullseye
- Pillar changes require a full docker restart saltstack to take effect; no hot-reload
- Salt-API runs HTTP only by default (disable_ssl: True); TLS requires manual reconfiguration
- Always-on sandbox devices (Cisco DevNet) depend on external network connectivity and third-party uptime
