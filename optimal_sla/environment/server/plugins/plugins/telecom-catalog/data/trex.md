# TRex

**Repo:** https://github.com/cisco-system-traffic-generator/trex-core    **License:** Apache-2.0    **Language:** C++

## TL;DR
A low-cost, high-speed stateful and stateless traffic generator built on DPDK, capable of L3-7 traffic generation at line rate on physical and virtual interfaces.

## What it provides
flow-simulation, bgp-simulation, stateful-traffic-generation, line-rate-packet-generation, ipv6-traffic, mpls-traffic, rest-api-control, dpdk-packet-processing, load-testing, pcap-replay, sip-traffic, l2-l7-traffic-generation, protocol-emulation, traffic-generation, python-automation-api, vxlan-traffic, ospf-simulation, stateless-traffic-generation, http-traffic-generation, ipv4-traffic, network-performance-testing

## What it needs
dpdk-compatible-nic, linux-kernel-hugepages, linux-kernel-5.4+, cpu-with-sse4-2, privileged-docker-mode, physical-or-virt-network-interface

## Protocols
ARP (RFC 826), BGP (eBGP/iBGP, RFC 4271, 7911, 8092), DHCP v4 client (RFC 2131), DHCPv6 client (RFC 8415), DNS, GRE, HTTP/HTTPS (L7 application emulation), ICMP (RFC 777), ICMPv6 (RFC 4443), IGMP v1/v2/v3 (RFC 3376), IPv4, IPv6, IPv6 Neighbor Discovery (RFC 4861/4862), MLD/MLDv2 (RFC 3810), MPLS, NSH, OSPF v2/v3, RIP v1/v2 / RIPng, RPKI (ipv4, ipv6, vpn4, vpn6, multicast, flow4, flow6), TCP, UDP, VXLAN

## Capability
TRex is a DPDK-based open-source traffic generator capable of producing L2–L7 traffic at up to 200 Gbps line rate. It supports stateless, stateful, and advanced stateful modes, making it suitable for benchmarking routing and switching hardware, testing firewalls and NAT devices, and emulating realistic application workloads. Control is available through an interactive console, a Python scripting API, or a desktop GUI.

## Traffic Generation Modes

- Stateless (STL): packet-based L2–L4 generation for routing and switching benchmarks, up to 10–30 Mpps per core
- Stateful (STF): connection-aware traffic with L7 application profiles for firewall, IPS, and NAT testing
- Advanced Stateful (ASTF): full TCP/UDP emulation with L7 application layer for realistic per-flow behavior
- EMU mode: client-side L3 protocol simulation including ARP, DHCP, neighbor discovery, IGMP, and BGP via BIRD

## Protocol Support

- L3/L4: IPv4, IPv6, TCP, UDP, ICMP, ICMPv6, MPLS, GRE, VXLAN, NSH
- Routing: BGP (eBGP/iBGP), OSPF v2/v3, RIP v1/v2/RIPng, RPKI
- Application: HTTP/HTTPS, DNS, DHCP v4/v6, IGMP v1/v2/v3, MLD/MLDv2, IPv6 Neighbor Discovery

## Traffic Configuration

- Field engine for dynamic per-packet field modification (source IP ranges, port ranges, etc.)
- Packet sizes from 64 bytes to 9 KB (jumbo frames)
- Rate specified as Mpps, L1 bandwidth, L2 bandwidth, or link percentage
- Traffic modes: continuous, burst, and multi-burst with inter-stream triggering
- Up to 10,000 parallel streams in stateless mode; millions of concurrent flows in stateful modes
- PCAP file import for traffic replay, including files up to 1 TB for deep packet inspection testing
- Multiple simultaneous L7 application profiles (HTTP, Citrix, and others)

## Measurement and Observability

- Per-stream and per-interface throughput statistics (hardware and software counters)
- Latency and jitter measurement per stream
- Packet loss detection and flow ordering validation
- BPF filter-based live traffic capture with Wireshark/PCAP export
- NAT/PAT dynamic translation learning and validation

## Fault Injection

- Arbitrary and malformed packet construction via Scapy field engine
- TCP SYN sequence randomization for connection tracking stress testing
- NAT/PAT translation table exhaustion simulation

## Constraints

- Requires a DPDK-compatible NIC; the kernel driver is bypassed and the interface is bound exclusively to DPDK
- Supported NIC vendors are limited to Intel, Mellanox, Broadcom, Cisco VIC, Napatech, and Amazon ENA — not all NICs are supported
- Runs on x86 or ARM server platforms only; concurrent flow capacity is memory-limited, not CPU-limited
- ASTF TCP implementation is a pragmatic approximation, not a full kernel-grade TCP stack
- Cross-flow L7 protocol fault injection is partial, covering only specific protocols such as RTSP and SIP
- No native HTTP/2 or gRPC protocol stacks; no built-in horizontal scaling across multiple generator nodes

## Constraints / What it can't do
- Requires DPDK-compatible NIC; physical interfaces must be bound to DPDK (kernel driver bypassed)
- Supported NIC vendors: Intel, Mellanox, Broadcom, Cisco VIC, Napatech, Amazon ENA; not all NICs are supported
- Runs on x86 or ARM server platforms only
- Concurrent flow capacity is memory-limited (not CPU-limited)
- ASTF TCP implementation is a pragmatic approximation, not a full kernel-grade TCP stack
- Cross-flow L7 protocol support is limited to specific protocols (e.g., RTSP, SIP mentioned as partial)
- No native HTTP/2 or gRPC protocol-specific stacks
- Cluster/horizontal scaling mode is limited to controller tests, not general-purpose multi-node generation
- Python client requires Python 2.7 or 3.x with specific library dependencies
