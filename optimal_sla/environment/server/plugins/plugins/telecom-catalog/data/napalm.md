# NAPALM

**Repo:** https://github.com/napalm-automation/napalm    **License:** Apache-2.0    **Language:** Python

## TL;DR
Network Automation and Programmability Abstraction Layer with Multivendor support. Provides a unified Python API to interact with different network device vendors for configuration management and state retrieval.

## What it provides
netconf-client, device-state-retrieval, ssh-cli-client, network-automation-library, config-mutation, eapi-client, nxapi-client, unified-getter-api, multi-vendor-network-api, configuration-diff, config-management

## What it needs
network-device-or-emulator, containerlab-or-gns3, python-3.8+, real-or-virtual-router

## Protocols
SSH, NETCONF, eAPI (Arista HTTP/REST), NXAPI (Cisco Nexus HTTP), CLI (via SSH/Telnet depending on driver), HTTP/REST

## Capability
NAPALM is a Python library that provides a unified, vendor-agnostic API for connecting to, configuring, and retrieving operational state from network devices. It abstracts vendor-specific CLIs and management APIs behind a single consistent interface, supporting Arista EOS, Cisco IOS, IOS-XR, NX-OS, Juniper JunOS, and other platforms. Agents can use NAPALM to automate multivendor network tasks without learning each platform's native tooling.

## State Retrieval

- Retrieve device facts: hostname, vendor, model, OS version, uptime, serial number, and interface list
- Query interface status, IP assignments, and traffic counters
- Inspect BGP neighbor relationships, neighbor detail, and BGP configuration
- Discover LLDP neighbors and their details
- Perform routing table lookups for specific prefixes
- Read ARP tables, IPv6 neighbor tables, and MAC address tables
- Retrieve NTP server, peer, and statistics information
- Collect SNMP community and configuration details
- Sample environment health: CPU load, memory usage, temperatures, power draw, and fan status
- Fetch system log entries
- Retrieve running, startup, or candidate configurations
- Execute active connectivity probes via ping and traceroute

## Configuration Management

- Load a full candidate configuration to replace the running configuration
- Load a partial candidate configuration to merge into the running configuration
- Generate candidate configurations from Jinja2 templates
- Compare a candidate configuration against the running configuration to produce a diff
- Commit a candidate configuration to make it active
- Discard a candidate configuration without applying changes
- Roll back a device to its previous configuration state

## Transport and Integration

- Connect to devices over SSH, NETCONF, or HTTP-based APIs depending on the vendor driver
- Invoke NAPALM from the command line using the bundled CLI client
- Integrate with Ansible via dedicated NAPALM modules
- Integrate with SaltStack and StackStorm using built-in or packaged support

## Constraints

- A real or emulated network device must be reachable; NAPALM has no built-in simulation or mock mode
- Getter method support varies by vendor driver; not every retrieval operation is available on every platform
- Some platforms require manual feature enablement before connections succeed (for example, the XML agent on IOS-XR or NXAPI on NX-OS)
- Atomic configuration replace and candidate-config workflows are not uniformly supported across all platforms
- Streaming telemetry via gNMI or gRPC is not available in the core library
- No fault injection, traffic generation, or chaos engineering capabilities are provided

## Constraints / What it can't do
- Requires Python 3.9 or later (as of version 5.1.0+)
- Some NOS require feature pre-enablement: XML agent on IOS-XR, NXAPI on NXOS
- Not all getter methods are implemented for all drivers — support matrix varies per vendor
- Atomic replace vs merge semantics differ by platform; not all platforms support candidate configs
- No built-in fault injection or traffic generation capabilities
- Real or emulated network devices required — no built-in mock/simulation mode
