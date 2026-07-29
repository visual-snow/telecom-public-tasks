# UPG-VPP

**Repo:** https://github.com/travelping/upg-vpp    **License:** Apache-2.0    **Language:** C

## TL;DR
GTP-U User Plane Gateway based on VPP (Vector Packet Processing). High-performance 5G UPF implementation.

## What it provides
5g-upf, gtp-u-gateway, pfcp-agent, user-plane-processing, packet-forwarding, vpp-dataplane, gtp-tunnel-management

## What it needs
linux-kernel-5.4+, dpdk-compatible-nic, vpp-build-environment, hugepages-support, docker-build-toolchain

## Protocols
GTP-U (3GPP TS 29.281) — encapsulation/decapsulation of user-plane traffic, PFCP (3GPP TS 29.244) — session establishment, modification, deletion, reporting, IPv4 and IPv6 — both inner (UE) and outer (transport) addressing, HTTP (L7 detection via regex proxy), UDP (traffic generation and PFCP transport), ICMP / ICMPv6 (ping traffic generation in tests), IPFIX (flow telemetry export), GTP-U extensions (sequence numbers, N-PDU, extension headers)

## Capability
UPG-VPP is an out-of-tree user-plane plugin that implements a GTP-U user plane per 3GPP TS 23.214 and TS 29.244 Release 15, deployable as a 5G UPF, PGW-U, or TDF-U. It pairs a high-performance vector packet processor data plane with a PFCP session-control server and an application detection framework for L7 traffic classification. The project is used in production by telecom operators and includes a Go-based end-to-end test framework that drives PFCP signalling and live traffic within isolated network namespaces.

## Operating Modes
- PGW mode: GTP-U encapsulation and decapsulation between access and SGi interfaces, IPv4 and IPv6
- TDF mode: transparent traffic detection without GTP-U tunnelling, IPv4 and IPv6
- GTP Proxy mode: relay GTP-U between access and core network interfaces, IPv4 and IPv6
- Single-core and multicore scheduling, selectable at startup
- Debug and release build variants

## Supported Protocols
- GTP-U (3GPP TS 29.281) for user-plane encapsulation and decapsulation
- PFCP (3GPP TS 29.244) for session establishment, modification, deletion, and reporting
- IPv4 and IPv6 for both inner UE addressing and outer transport addressing
- HTTP L7 detection via regex-based TCP proxy
- IPFIX for flow telemetry export
- ICMP and ICMPv6, UDP

## Traffic Measurement and Reporting
- Volume-based and duration-based Usage Reporting Rules per PFCP session
- Volume quota enforcement with threshold-triggered session reports
- Periodic reporting via measurement period intervals
- Start-event triggered reporting
- IPFIX flow records exported to a configurable collector
- Live flow state inspection via the VPP CLI

## Application Detection
- L7 regex matching and IP filter rules for classifying application traffic
- TCP proxy with configurable MSS for URL-based detection
- Per-application rule sets managed through VPP CLI commands

## Session and Routing Control
- PFCP session establishment, modification, and deletion per 3GPP TS 29.244
- Packet Detection Rules, Forwarding Action Rules, and URR hot-swap mid-session
- Named VRF-backed network interface contexts for access, core, and SGi segments
- TDF uplink table for subscriber routing in transparent detection mode

## Fault Injection and Testing
- GTP-U extension header and corrupt datagram injection at configurable frequency
- Connection flood stress tests for PFCP and data-plane load
- PDR replacement mid-session to validate rule hot-swap
- MTU edge-case and fragmentation boundary tests
- NAT pool exhaustion tests (TDF mode, IPv4 only)
- Routing policy change tests mid-session
- Process pause and debugger attachment options for failure inspection

## Constraints
- Buffer Action Rules are not implemented
- QoS Enforcement Rules are not implemented
- Lawful Intercept FAR action destination is not implemented
- Ethernet bearer support is not implemented
- PFCP error handling is incomplete; errors in session procedures may not propagate correctly
- The data-plane heap cannot grow beyond its initial allocation; large deployments must pre-configure a larger heap at startup
- IP fragments larger than approximately 2 KiB cannot be produced unless buffer size is increased at startup
- IP reassembly is limited to 8 fragments; large PFCP datagrams may exceed this limit
- UDP datagrams over 1500 bytes are split by default rather than IP-fragmented; a startup configuration workaround is required
- Zero UDP checksum bug affects PFCP Session Modification Responses for IPv6 PFCP endpoints; the workaround is to use an IPv4 PFCP endpoint
- Built and tested on Linux only; no Windows support

## Constraints / What it can't do
- Buffer Action Rules (BAR) are not implemented
- QoS Enforcement Rule (QER) is not implemented
- FAR action with LI (Lawful Intercept) destination is not implemented
- Ethernet bearer support is not implemented
- PFCP error handling is incomplete — errors in Sx procedures may not be properly propagated
- VPP heap cannot be expanded beyond the initial size (default 1 GiB); large deployments must pre-configure a larger heap
- VPP cannot chain buffers for IP fragments, so IP fragments larger than ~2 KiB cannot be produced unless buffer size is increased
- VPP IP reassembly is limited to 8 fragments (patched from upstream default of 3); large PFCP datagrams may still exceed this
- PFCP FIFO default size is 64 KiB; high-rate PFCP traffic can overflow it
- UDP datagrams >1500 bytes are split by default (not IP-fragmented); requires 'udp { mtu }' workaround
- Zero UDP checksum bug on PFCP Session Modification Responses for IPv6 PFCP endpoints (workaround: use IPv4 PFCP endpoint)
- Built and tested only on Linux (Ubuntu/Debian); no Windows support
- CI runs only for pushes to branches within the repository itself (no fork CI)
- Per-commit Docker images expire after 7 days
