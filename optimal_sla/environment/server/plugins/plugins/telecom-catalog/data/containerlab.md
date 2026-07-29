# Containerlab

**Repo:** https://github.com/srl-labs/containerlab    **License:** BSD-3-Clause    **Language:** Go

## TL;DR
CLI for orchestrating and managing container-based networking labs. Starts containers, builds virtual wiring between them to create lab topologies, and manages lab lifecycle. Supports 40+ NOS kinds including Nokia SR Linux, Arista cEOS, Cisco XRd, Juniper cRPD, SONiC, and VM-based routers via vrnetlab.

## What it provides
rootless-container-support, multi-vendor-topology, link-impairment, mpls-dataplane, containerized-nos, snmp-agent, packet-capture, topology-as-code, restconf-api, infrastructure-as-code, network-lab-orchestration, vrnetlab-vm-integration, gnmi-telemetry, ansible-inventory-generation, sr-segment-routing, netconf-server, vxlan-overlay, vscode-extension, nornir-inventory-generation, topology-mutation, config-mutation, topology-graph-export, isis-routing, grpc-interface, ospf-routing, node-failure-simulation, cicd-network-testing, fault-injection, bgp-routing, evpn-fabric

## What it needs
docker-engine, linux-host, linux-kernel-5.4+, vendor-nos-images, privileged-or-rootless-container-runtime

## Protocols
BGP, EVPN, IS-IS, OSPF, MPLS, SR (Segment Routing), NETCONF, RESTCONF, gNMI, gRPC, SNMP, SSH

## Capability
# Containerlab

Containerlab is a CLI tool that orchestrates container-based network labs by parsing declarative topology files and automatically wiring virtual links between nodes. It supports over 50 network operating system kinds from vendors including Nokia, Arista, Cisco, and Juniper, covering both containerized and VM-backed platforms. It does not include a built-in traffic generator, telemetry stack, or graphical interface.

## Topology Definition and Deployment

- Define multi-node topologies in YAML, specifying nodes, kinds, links, and management settings
- Deploy or destroy an entire lab with a single command
- Inject per-node startup configurations at deploy time for most supported platforms
- Snapshot running node configurations back to the filesystem
- Generate static topology diagrams from definition files without deploying

## Protocol and Management Plane Support

- Routing protocols available across supported NOS kinds: BGP, EVPN, IS-IS, OSPF, MPLS, Segment Routing
- Management access via SSH, NETCONF, RESTCONF, gNMI, gRPC, and SNMP
- Automated TLS certificate provisioning for nodes that require it

## Lab Scaling and Automation

- Built-in CLOS/fabric topology generator for scaled spine-leaf lab creation
- Non-interactive mode suitable for integration into CI/CD pipelines
- Node labels and groups allow selective operations across subsets of a topology

## Traffic and Measurement

- No native traffic generation or packet capture
- External traffic generators can be added as nodes within the topology
- Node status and management addressing are inspectable via the inspect command

## Constraints

- Requires a Linux host with Docker; does not run natively on macOS or Windows without a Linux VM
- VM-backed router images must be built separately by the user from vendor-supplied ISOs; images are not redistributed
- Containerized NOS images require vendor-specific licensing and image pull agreements
- Concurrent topologies share the host kernel network namespace; interface name collisions must be managed by the operator
- Fault injection and link impairment are not natively supported and must be applied through host-level tools outside Containerlab

## Constraints / What it can't do
- Requires Linux host with Docker; does not run natively on macOS or Windows without a Linux VM
- VM-backed NOS images (vrnetlab) must be built separately by the user from vendor-supplied ISOs — images are not redistributed
- Container-based NOS images (cEOS, XRd, cRPD) require vendor-specific licensing and image pull agreements
- Concurrent topology deployments share the host kernel network namespace, so interface name collisions must be managed
- No built-in traffic generation or packet capture; external tools (tcpdump, IXIA-C, Ostinato) must be added as lab nodes
