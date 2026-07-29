# Arista cEOS Lab Demo

**Repo:** https://github.com/arista-netdevops-community/ceos_lab_demo    **License:** Proprietary (free download with account)    **Language:** N/A

## TL;DR
Demonstration lab for Arista cEOS (containerized EOS) with NETCONF, gNMI, and eAPI management enabled. Shows how to build and run Arista container labs.

## What it provides
netconf-server, gnmi-server, rest-api-eapi, ssh-cli-access, containerized-network-os, arista-eos-emulation, yang-datastore, network-automation-lab

## What it needs
arista-account-registration, ceos-image-manual-download, containerlab-runtime, docker-engine, high-memory-10gb-plus, high-cpu-8vcpu-plus

## Protocols
EBGP (External BGP) — primary data-plane routing protocol demonstrated, eAPI (Arista HTTP JSON-RPC) — exposed on ports 6031–6033 mapped from container port 6030, SSH — management CLI access on host ports 2001–2003, NETCONF — available via EOS but not explicitly configured in demo, gNMI — available via EOS but not explicitly configured in demo

## Capability
This sandbox provides a three-node Arista containerized EOS lab arranged in a triangle topology with EBGP pre-configured between all peers. Each node runs as a separate autonomous system, giving operators a realistic multi-AS environment on a single host. The lab is managed entirely through a Makefile that handles bring-up, teardown, and interactive CLI access.

## Network Topology

- Three Arista cEOS switches connected in a full triangle (each node peers with the other two)
- Each switch operates in its own BGP autonomous system (65001, 65002, 65003)
- Dedicated out-of-band management network separate from the three point-to-point data-plane links

## Management Interfaces

- eAPI (HTTP JSON-RPC) available on all three nodes for programmatic command execution
- SSH access to each node's EOS CLI for interactive troubleshooting and configuration
- NETCONF available through EOS on all nodes (not pre-configured in demo startup configs)
- gNMI available through EOS on all nodes (not pre-configured in demo startup configs)

## Routing and Protocol Support

- EBGP sessions established at startup between all three node pairs
- BGP adjacency state inspectable via standard EOS show commands
- Per-device startup configurations stored as flat files and applied at container launch

## Observability

- BGP session state readable through eAPI queries or interactive CLI
- No streaming telemetry or gNMI Subscribe configuration included
- No pre-built dashboards or time-series database integrations present

## Automation Layer

- Single Makefile drives all lifecycle operations: bring-up, teardown, and per-node CLI access
- Startup configurations are version-controlled flat files, editable before launch

## Constraints

- The cEOS image must be downloaded manually from the Arista support portal, which requires a registered account; it is not bundled with the lab
- The image version is pinned and cannot be changed without editing the Makefile
- A mandatory 120-second delay follows bring-up before the topology becomes usable
- No fault injection, link-failure simulation, or high-availability topology variants are included
- No automated test harness or CI/CD integration is present

## Constraints / What it can't do
- Requires manual download of cEOS-lab-4.23.3M.tar.xz from Arista (login-gated; not publicly downloadable)
- Image version is pinned to ceosimage:4.23.3M — no version flexibility without editing Makefile
- All containers require Docker privileged mode
- 120-second mandatory wait after 'make up' before containers are ready
- No docker-compose.yml present — topology is managed entirely through a hand-written Makefile
