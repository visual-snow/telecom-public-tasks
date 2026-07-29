# SONiC (Software for Open Networking in the Cloud)

**Repo:** https://github.com/sonic-net/sonic    **License:** Apache-2.0    **Language:** HTML

## TL;DR
Free and open-source network operating system based on Linux for switches from multiple vendors. Modular Docker container architecture with each network function in its own container.

## What it provides
virtual-switch-sonic-vs, network-operating-system, qos-management, snmp-agent, containerized-nos, containerlab-integration, data-center-switching, lacp-bonding, rdma-support, config-mutation, ospf-routing, lldp-discovery, ecmp-load-balancing, pfc-flow-control, modular-docker-architecture, bgp-routing, sflow-telemetry

## What it needs
linux-kernel-5.4+, containerlab, docker-engine, x86-64-host, privileged-container-runtime

## Protocols
BGP, ECMP, LACP, LLDP, OSPF, PFC (Priority Flow Control), QoS, RDMA, SNMP, sFlow, gNMI (gRPC Network Management Interface), VLAN, LAG (Link Aggregation)

## Capability
SONiC (Software for Open Networking in the Cloud) is a free, open-source network operating system built on Linux that runs on vendor-agnostic switches and ASICs. It uses a modular service architecture where each network function operates as an independent unit, sharing a central Redis-based state store. The platform has been production-hardened in large cloud-provider data centers and supports both physical hardware and a virtual switch mode for development and testing.

## Routing and Protocol Support

- BGP routing with neighbor management, prefix advertisement, and ECMP path selection via an FRRouting-based routing service
- OSPF support alongside BGP for interior gateway routing
- LACP-based link aggregation and LAG management
- LLDP neighbor discovery for topology awareness
- VLAN segmentation and Layer 2 switching
- Priority Flow Control and QoS for lossless RDMA/RoCE traffic

## Observability and Measurement

- Interface counters and per-port statistics available through the CLI
- Routing table inspection and BGP neighbor/prefix status queries
- SNMP polling via a dedicated SNMP agent service
- sFlow packet sampling and export for traffic analysis
- gNMI/gRPC streaming telemetry for real-time state export
- PFC watchdog metrics for RDMA congestion detection
- System memory and process status checks

## Configuration

- JSON-based configuration loaded into the central Redis CONFIG_DB at startup
- Full CLI for runtime inspection and configuration changes
- YANG models for structured configuration validation
- Minigraph XML for datacenter-style topology provisioning

## Operating Modes

- Virtual switch mode for software-only simulation without physical ASIC hardware
- Bare-metal production deployment via ONIE-based installation
- VM/KVM mode for learning and integration testing

## Constraints

- Hardware support requires a Switch Abstraction Interface implementation from the ASIC vendor; not all switch hardware is supported
- The central Redis database service is a single coordination point that all other services depend on for shared state
- Virtual switch mode does not emulate full ASIC forwarding performance or all hardware-specific features
- Configuration changes to hardware-forwarding paths require a synchronization round-trip through the ASIC daemon, introducing latency compared to software-only stacks
- No built-in fault injection or traffic generation framework; external tools are required for load testing and chaos scenarios

## Constraints / What it can't do
- Requires Switch Abstraction Interface (SAI) implementation from the ASIC vendor — not all hardware is supported
- Master coordination repository only; actual component source code lives in separate sub-repositories (sonic-buildimage, sonic-swss, sonic-frr, etc.) which must be checked out individually
- Redis DATABASE container is a single point of coordination — all containers depend on it for state
- Virtual switch mode does not emulate full ASIC forwarding performance or all ASIC-specific features
- Configuration changes to hardware-forwarding paths require syncd/SAI round-trip, introducing latency compared to software-only stacks
