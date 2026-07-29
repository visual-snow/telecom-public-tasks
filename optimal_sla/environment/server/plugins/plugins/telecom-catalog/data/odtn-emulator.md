# ODTN-emulator

**Repo:** https://github.com/opennetworkinglab/odtn-emulator    **License:** unknown    **Language:** Shell

## TL;DR
ODTN project emulator running OpenConfig-compliant NETCONF devices using Netopeer2. Docker-compose creates multiple emulated optical transport nodes.

## What it provides
openconfig-device-emulator, netconf-server, optical-transport-emulation, netopeer2-server, config-mutation, yang-datastore, ssh-server, tapi-emulator, multi-node-topology, sysrepo-datastore

## What it needs
docker-compose, docker-engine, linux-host

## Protocols
NETCONF (RFC 6241) over SSH on port 830 — used by OpenConfig emulators, SSH on port 22 — auxiliary access to OpenConfig containers, HTTP/REST on port 1234 — used by TAPI emulator (RESTCONF-style endpoint), YANG — data modelling language for all OpenConfig and TAPI schemas, TAPI 2.1 — Transport API schema for the OLS emulator

## Capability
The ODTN-emulator provides software-simulated optical transport network nodes for testing and developing network management applications without physical hardware. It models two complementary node types — OpenConfig-compliant terminal devices and a TAPI 2.1 optical line system — together forming a minimal but representative disaggregated optical network topology.

## OpenConfig Terminal Device Emulation
- Simulates Cassini-model terminal devices with line-side and client-side optical components
- Exposes 16 optical channel components per node, each reporting output and input power with instant, average, minimum, and maximum readings at 60-second intervals
- Accepts configuration of per-channel target output power via NETCONF edit-config operations
- Two independent terminal device instances run simultaneously, enabling multi-node management scenarios

## TAPI Optical Line System Emulation
- Models the optical line system components that sit between terminal devices in an Open Line System architecture
- Exposes a network topology of 2 devices, 64 ports, and 12 links via a REST interface
- Implements TAPI 2.1 schema for topology and connectivity service queries
- Serves static pre-loaded state; no runtime provisioning workflows are supported

## Protocol Interfaces
- NETCONF over SSH for all OpenConfig terminal device interactions
- HTTP REST for all TAPI optical line system interactions
- YANG data models underpin all OpenConfig and TAPI schemas

## Constraints
- All emulated state is loaded from static XML files at startup and does not change at runtime; power values are fixed and no degradation or failure simulation is available
- YANG schemas are patched at startup to work around datastore limitations, causing them to diverge from canonical upstream OpenConfig definitions
- The TAPI emulator has no NETCONF interface and no authentication; the OpenConfig emulators use hardcoded credentials with no hardening
- The third emulator variant (Lumentum) exists in source but is not wired into the default multi-node deployment
- No streaming telemetry, gNMI, SNMP, or fault injection interfaces are available
- State does not persist across restarts; each start re-initializes all nodes from static configuration files

## Constraints / What it can't do
- ncclient version must be exactly 0.6.3 — higher versions break the netconf-console test client
- Netopeer2 version pinned to v0.7-r1; libyang to v0.16-r3; libnetconf2 to v0.12-r1; sysrepo to v0.7.7 — these are old pinned versions incompatible with current upstream
- OpenConfig YANG files are patched at container start (leafref converted to uint32, 'config false' statements removed) to work around sysrepo limitations — modified schemas diverge from upstream OpenConfig
- TAPI emulator is a static Java server stub; it does not implement dynamic state changes or provisioning workflows
- Base image is Ubuntu 18.04 (EOL); build pulls source from external git repos at image build time, making reproducibility dependent on network availability
- No authentication hardening: NETCONF user/password is root/root; TAPI endpoint has no authentication
