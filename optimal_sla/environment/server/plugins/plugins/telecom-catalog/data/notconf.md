# Notconf

**Repo:** https://github.com/notconf/notconf    **License:** MIT    **Language:** Shell

## TL;DR
NETCONF/RESTCONF device simulator built on Netopeer2 and rousette. Drop-in replacement for Cisco NSO netsim. Designed for testing network automation systems with minimal resource consumption compared to full VMs.

## What it provides
cisco-xr-model, netconf-server, juniper-junos-model, sysrepo-backend, device-simulator, netopeer2-server, nokia-sros-model, config-mutation, multi-arch-container, yang-datastore, ietf-yang-model, custom-yang-loader, rousette-restconf, netsim-replacement, restconf-server

## What it needs
docker-runtime, docker-compose

## Protocols
NETCONF (port 830), RESTCONF (HTTP/2, port 80), SSH (transport for NETCONF), YANG (data modeling language for modules)

## Capability
Notconf is a NETCONF/RESTCONF device simulator built on Netopeer2, Rousette, and Sysrepo. It exposes standard network management interfaces without performing any real network functions, making it a drop-in replacement for Cisco NSO netsim in test and automation environments. Pre-built profiles are available for Cisco IOS XR, IETF models, Juniper JUNOS, and Nokia SROS.

## Protocols

- NETCONF over SSH
- RESTCONF over HTTP/2
- YANG data modeling for module definitions

## Configuration

- YANG modules loaded automatically from a designated directory at startup
- Optional YANG features enabled via a CSV file listing module-name and feature-name pairs
- Startup datastore seeded from XML files at container initialization
- Operational data loaded from XML files at startup with hot-reload on file change
- A single shared credential set is used for all access; no per-user or role-based authentication is available

## Operating Modes

- Standard mode: normal NETCONF/RESTCONF service
- Debug mode: verbose logging variant for troubleshooting

## Observability

- No built-in metrics or telemetry collection
- Debug image variant emits verbose logging for inspection

## Constraints

- Exposes management interfaces only — no actual network functions are performed; no packet forwarding or routing protocol execution occurs
- Single credential set for all access; no per-user or role-based credential configuration is supported
- State is not persisted across restarts unless a volume is mounted externally
- No fault injection, chaos simulation, or failure mode capability
- No support for gNMI or gRPC-based management protocols

## Constraints / What it can't do
- Simulator exposes management interfaces only — no actual network functions are performed (no packet forwarding, no routing protocol execution)
- Single credential set (admin/admin) for all access; no per-user or role-based credential configuration documented
- Multi-architecture support limited to x86_64 and aarch64
- Build prerequisites require Make, Git, and xmlstarlet; Docker or Podman required for container execution
