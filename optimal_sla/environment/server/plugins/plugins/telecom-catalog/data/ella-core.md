# Ella Core

**Repo:** https://github.com/ellanetworks/core    **License:** Apache-2.0    **Language:** Go

## TL;DR
Lightweight 5G core for private networks. Single binary with embedded database, eBPF-based data plane delivering 10+ Gbps throughput and sub-millisecond latency.

## What it provides
nas-protocol-handling, sbi-rest-interface, 5g-core-nrf, embedded-database, single-binary-core, ebpf-data-plane, web-dashboard, 5g-core-udm, pfcp-session-management, gtp-u-tunneling, private-5g-core, 5g-core-amf, config-mutation, ngap-protocol-handling, 5g-core-smf, 5g-core-upf, 5g-core-ausf

## What it needs
linux-kernel-5.15+, ebpf-support, sctp-support, ueransim-or-gnb-simulator, privileged-container-mode

## Protocols
NAS (Non-Access Stratum) — UE registration and session management signaling, NGAP (N2 interface) — gNB control plane over SCTP, default port 38412, PFCP (N4 interface) — SMF-UPF session establishment, GTP-U (N3 interface) — user plane encapsulation between gNB and UPF, SBI (Service-Based Interface) — internal NF communication over HTTP/2, 5G RedCap — reduced-capability IoT device support

## Capability
Ella Core is a production-oriented open-source 5G core network that consolidates all standard network functions into a single binary with an embedded database and eBPF-based data plane. It is designed for private network deployments in factories, warehouses, stadiums, ships, and remote sites, and exposes a REST API and web UI for full lifecycle management.

## Core Network Functions

- AMF handles UE registration, mobility, and NGAP signaling with the radio access network
- SMF manages PDU session establishment and lifecycle via PFCP toward the UPF
- UPF processes user-plane traffic using an eBPF/XDP data plane capable of 10+ Gbps throughput and sub-millisecond latency
- UDM/UDR stores subscriber profiles and credentials in an embedded SQLite database
- AUSF performs 5G authentication (5G-AKA and EAP-AKA')
- NRF provides internal network function registration and discovery over the Service-Based Interface

## Protocol Support

- NAS over N1 for UE registration, authentication, and session management signaling
- NGAP over N2 (SCTP) for gNB control-plane communication with the AMF
- PFCP over N4 for SMF-to-UPF session control
- GTP-U over N3 for user-plane encapsulation between the gNB and UPF
- SBI (HTTP/2) for internal communication between network functions
- 5G RedCap for reduced-capability IoT device support

## Configuration and Modes

- Configured via a single YAML file; log level (debug/info/warn/error) and output destination are independently settable for system and audit logs
- XDP attachment mode is selectable: generic (all NICs including virtual), native (requires driver support), or offload (NIC hardware)
- Telemetry export to any OTLP-compatible collector is toggled and endpoint-configured in the same file

## Observability

- Prometheus-compatible metrics endpoint for scraping by any metrics collector
- OpenTelemetry traces, metrics, logs, and profiles exportable via OTLP
- Structured audit log written to stdout or a file
- Real-time flow monitoring and usage reports available through the web UI

## Constraints

- Requires a Linux host with eBPF/XDP kernel support; non-Linux environments are not supported
- The container must run in privileged mode to access eBPF and network namespaces
- The N6 (external data network) interface must be reachable outside the container network; UE packets are silently dropped on isolated internal networks
- Minimum resource footprint is 1 CPU core, 1 GB RAM, and 10 GB disk
- Single-process architecture with no documented horizontal scaling or high-availability mode
- No built-in fault injection or chaos engineering capability

## Constraints / What it can't do
- Requires Linux with eBPF/XDP support; not portable to non-Linux hosts
- Container must run privileged (privileged: true) for eBPF and network namespace access
- N6 network must NOT be Docker-internal — UE packets are dropped on internal networks
- Minimum hardware: 1 CPU core, 1 GB RAM, 10 GB disk
- Single-binary single-process architecture — no horizontal scaling or HA mode documented
- No built-in fault injection capability; no chaos/failure simulation tooling in repo
