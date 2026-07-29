# ExaBGP

**Repo:** https://github.com/exa-networks/exabgp    **License:** BSD-3-Clause    **Language:** Python

## TL;DR
BGP Swiss Army Knife of networking. BGP implementation enabling interaction with BGP networks using Python scripts or external programs via a simple JSON API.

## What it provides
json-api-control-plane, traffic-engineering, mpls-signaling, config-mutation, flowspec-ddos-mitigation, bgp-policy-testing, traffic-generation, srv6-support, evpn-simulation, python-scripting-interface, bgp-ls-topology-advertisement, bgp-route-injection, vpls-emulation

## What it needs
bgp-peer-router, linux-host, python-3.6+

## Protocols
BGP (ASN4, IPv4/IPv6 unicast and multicast), MPLS, VPLS, FlowSpec (RFC 5575 / RFC 8955), EVPN, BGP-LS, SRv6, VPNv4 / VPNv6 (L3VPN), MUP, Graceful Restart, Enhanced Route Refresh, Add-Path, Extended Next-Hop, AIGP

## Capability
ExaBGP is a pure-Python BGP implementation that exposes a JSON/text API so external programs can inject, withdraw, and inspect BGP routes without touching the FIB. It is used for DDoS mitigation via FlowSpec, anycast management, traffic engineering, and network monitoring.

## Protocols

- BGP with 4-byte ASN support, IPv4/IPv6 unicast and multicast
- MPLS, VPLS, VPNv4/VPNv6 (L3VPN), EVPN, BGP-LS, SRv6, MUP
- FlowSpec (RFC 5575 / RFC 8955) for traffic rate-limiting, discard, and redirect
- Graceful Restart, Enhanced Route Refresh, Add-Path, Extended Next-Hop, AIGP

## Modes

- Server mode: runs the BGP daemon from a configuration file
- CLI mode: interactive interface to a running daemon
- Decode mode: offline parser for raw BGP UPDATE messages
- Healthcheck mode: built-in health probe with automatic route announcement and withdrawal
- Validate mode: checks configuration syntax without starting the daemon

## Measurement and Observation

- Emits JSON-formatted BGP UPDATE messages to stdout, including neighbor, direction, NLRI, and attributes
- Reports BGP session state events via the external process API
- Decode subcommand converts raw BGP UPDATE hex to JSON for offline analysis
- Healthcheck script reports service health and triggers route changes based on probe results

## Configuration

- Single INI-like configuration file; neighbor blocks define peers with AFI/SAFI, ASN, timers, and capabilities
- Process blocks wire external programs to the API via stdin/stdout pipes
- Environment variables override any configuration setting
- Extensive library of example configuration files covering unicast, multicast, L3VPN, EVPN, FlowSpec, BGP-LS, and API patterns

## Fault Injection

- Route announcement and withdrawal via stdin pipe commands to an external process
- FlowSpec rules applied dynamically for traffic manipulation or DDoS mitigation
- Healthcheck-driven route withdrawal on probe failure to simulate failover
- silence-ack API command disables ACK messages for testing programs that do not handle them

## Constraints

- ExaBGP does not manipulate the FIB; a separate dataplane such as FRRouting or the Linux kernel is required if kernel routing table changes are needed
- API communication is exclusively stdin/stdout; external programs must handle or suppress ACK messages, or use the silence-ack option for compatibility with older scripts
- No built-in route reflector or full routing table — ExaBGP is a BGP edge tool, not a full-featured router daemon
- No OSPF, IS-IS, or other IGP support — BGP only
- No NETCONF/YANG or gRPC interface — the API is stdin/stdout JSON/text only

## Constraints / What it can't do
- Does NOT manipulate the FIB — ExaBGP is a BGP speaker only; a separate dataplane (e.g., BIRD, FRRouting, Linux kernel) is needed if FIB changes are required
- Python 3.12+ required for the 6.0/main branch; Python 3.8+ for the stable 5.0 branch
- API communication is stdin/stdout-based; external programs must handle or suppress ACK messages (use silence-ack for legacy scripts written for 3.4)
- No built-in GUI or web interface — all interaction is via config file, CLI pipe, or external process API
- ulimit -n must be >= 64000 for running the full functional test suite
