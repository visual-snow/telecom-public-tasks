# Kathara

**Repo:** https://github.com/katharaframework/kathara    **License:** GPL-3.0    **Language:** Python

## TL;DR
Lightweight container-based network emulation system. Successor to Netkit. Each network device runs as a container interconnected by virtual L2 LANs. Supports Docker and Kubernetes backends.

## What it provides
multi-container-networking, kubernetes-backend, virtual-l2-lan, container-based-topology, packet-capture, network-emulation, docker-backend, python-api, agentic-network-troubleshooting, p4-dataplane, topology-mutation, lab-scenario-automation, config-mutation, isis-routing, ospf-routing, rip-routing, node-failure-simulation, openvswitch-integration, frrouting-integration, openflow-sdn, quagga-integration, dns-server, bgp-routing

## What it needs
docker-engine, linux-host-recommended, k8s-cluster

## Protocols
BGP, OSPF, RIP, IS-IS, DNS, OpenFlow, P4, SSH/CLI

## Capability
# Kathara

Kathara is a lightweight network emulation system that models full network topologies by running each virtual device as an isolated container interconnected through virtual Layer 2 segments. It is the successor to Netkit and supports both local single-host deployments and distributed Kubernetes-based scenarios. It does not include built-in traffic generation, packet capture, or a graphical topology editor.

## Routing and Protocol Support

- Emulates BGP, OSPF, RIP, and IS-IS routing protocols via pre-built router images
- Supports DNS configuration and resolution across emulated networks
- Enables software-defined networking scenarios using OpenFlow and P4

## Topology and Configuration

- Network topology defined declaratively through a single topology file per scenario
- Per-device startup scripts apply interface configuration and daemon setup at boot
- Python API available for programmatic scenario construction and automation
- Custom device images can be assigned per node within a scenario

## Operational Modes

- Local mode runs scenarios entirely on a single host using the local container engine
- Kubernetes mode (Megalos) distributes devices across a cluster for larger-scale emulation
- CLI commands manage full scenario lifecycle: start, stop, inspect, and clean
- Python library provides the same lifecycle control programmatically

## Constraints

- No native packet capture or traffic measurement tooling; any monitoring depends on tools pre-installed in device images
- No built-in fault injection primitives; link failures require manual interface removal or container termination
- Kubernetes mode requires a pre-configured cluster and is not suitable for offline single-host use without a container engine
- No REST API, web dashboard, or native controls for packet loss, latency, or jitter injection

## Constraints / What it can't do
- No built-in traffic measurement or packet capture tooling — relies on tools installed inside container images
- No native fault injection primitives — link failures must be simulated by manually removing virtual interfaces or stopping containers
- Kubernetes (Megalos) mode requires a pre-configured cluster; not suitable for fully offline or air-gapped single-host use without Docker
- Network scenarios are file-system-bound directories; no GUI or web-based topology editor is included
