# Nokia SR Linux Container Image

**Repo:** https://github.com/nokia/srlinux-container-image    **License:** BSD-3-Clause    **Language:** Shell

## TL;DR
Freely distributed official Nokia SR Linux container image. No registration, licensing, or contract required. Runs as a Docker container with full NETCONF, gNMI, and CLI management.

## What it provides
netconf-server, gnmi-server, ssh-cli, config-mutation, isis-routing, ospf-routing, json-rpc-api, yang-datastore, streaming-telemetry, network-os-container, evpn-overlay, containerlab-integration, bgp-routing, grpc-server, vxlan-tunneling

## What it needs
linux-kernel-4.0+, docker-runtime, 2-vcpu-minimum, 4gb-ram-minimum, containerlab-optional

## Protocols
BGP, EVPN, IS-IS, JSON-RPC, NETCONF, OSPF, SSH/CLI, VXLAN, gNMI, gRPC

## Capability
Nokia Service Router Linux (SR Linux) is a fully open network operating system (NOS) distributed as a free container image with no registration, licensing, or contract requirements. It is designed for learning, demonstration, testing, and CI environments, and supports a broad set of data-center routing and management protocols.

## Configuration

- NETCONF (RFC 6241) for structured configuration management
- gNMI SetRequest for programmatic, model-driven configuration
- JSON-RPC API for configuration and state queries
- CLI over SSH for interactive configuration sessions

## Routing and Control Plane

- BGP, OSPF, and IS-IS for IP routing
- EVPN and VXLAN for overlay and data-center fabric scenarios

## Telemetry and State Retrieval

- gNMI streaming telemetry for operational state and counters
- NETCONF get/get-config for point-in-time state retrieval

## Lab and Topology Integration

- Runs as a standalone containerized node for single-device testing
- Operates as a topology node in multi-node labs (e.g., via Containerlab)

## Constraints

- Not intended for production deployment; scoped to learning, demo, test, and CI environments only
- No Nokia support SLA is available through this container image distribution
- No fault injection or traffic generation tooling is bundled in this image
- Requires a Linux host with Docker and elevated network privileges due to NOS kernel requirements

## Constraints / What it can't do
- Explicitly not intended for production deployment — image is scoped to learning, demo, test, and CI environments only
- No licensing or registration required, but this also means no Nokia support SLA for the container image distribution
- Requires Linux host with Docker; container runs as a privileged/network-capable container due to NOS kernel requirements
- Latest release at time of research is 26.3.1 — versioning follows Nokia SR Linux software release cadence
