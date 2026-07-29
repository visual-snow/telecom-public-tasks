# Ixia-c (Open Traffic Generator)

**Repo:** https://github.com/open-traffic-generator/ixia-c    **License:** MIT    **Language:** Shell/Go

## TL;DR
A modern, API-driven multi-container traffic generator implementing the Open Traffic Generator (OTG) standard for testing L2-7 network devices at any scale.

## What it provides
l2-l7-traffic-engine, ipv4-ipv6-traffic, multi-container-orchestration, protocol-emulation, vxlan-traffic-generation, rest-api-control-plane, gtp-traffic-generation, scripted-test-scenarios, traffic-generation, otg-api-server, load-testing

## What it needs
docker-compose, linux-kernel-5.4+, python-snappi-sdk, sufficient-cpu-cores

## Protocols
Ethernet, VLAN, VXLAN, GTPv1, GTPv2, IPv4, IPv6, ICMP, ICMPv6, GRE, UDP, TCP

## Capability
# Ixia-c (Open Traffic Generator)

Ixia-c is an API-driven, multi-component traffic generator that implements the Open Traffic Generator (OTG) standard for programmatic generation and measurement of L2–L7 network traffic. It is used to test network devices by sending configurable traffic flows and collecting per-port and per-flow statistics. It does not include protocol state-machine emulation (such as BGP, OSPF, or IS-IS), built-in fault injection, or a graphical interface.

## Traffic Generation

- Continuous and burst transmission modes
- Rate specified as packets-per-second or as a percentage of line rate
- Supports point-to-point (two-arm), one-arm, and three-arm mesh topologies
- Up to 256 flows per port in the community edition

## Supported Protocols

- Layer 2: Ethernet, VLAN
- Layer 3: IPv4, IPv6, GRE, ICMP, ICMPv6
- Layer 4: TCP, UDP
- Tunneling: VXLAN, GTPv1, GTPv2

## Measurement and Observability

- Per-port statistics: transmitted and received frame counts, byte counts, and rates
- Per-flow statistics: transmitted and received frame counts, byte counts, and rates
- One-way latency per flow: minimum, maximum, and average
- Packet capture with filtering, exportable as a standard capture file

## Control Interface

- REST API over HTTPS accepting OTG JSON payloads
- Python SDK (snappi) and Go SDK (gosnappi) for programmatic control
- All interaction is API-only; no GUI is provided

## Constraints

- Community edition is limited to 256 flows per port; higher flow counts require the commercial variant
- Throughput is bounded in the community edition; Tbps-scale testing requires the commercial Keysight KENG variant
- Requires a minimum of 2 x86_64 CPU cores and 7 GB RAM per deployment
- Traffic engine processes must run with elevated privileges to access the network interface at the packet level
- Protocol headers beyond the 12 built-in types are not natively supported; custom frame construction requires external tooling
- No fault injection, packet delay, or packet loss emulation is available in the provided environment

## Constraints / What it can't do
- Maximum 256 flows per port in the community edition
- Requires minimum 2 x86_64 CPU cores and 7 GB RAM per deployment
- Traffic engine containers must run privileged (privileged: true) to use af_packet
- Community edition throughput is kbps–Gbps range; Tbps scale requires the commercial Keysight KENG variant
- No hugepages by default (OPT_NO_HUGEPAGES=Yes); enabling hugepages requires host kernel configuration
- Unsupported protocol headers (beyond the built-in 12) require external tooling such as Scapy to construct raw frames
