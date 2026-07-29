# KNE (Kubernetes Network Emulation)

**Repo:** https://github.com/openconfig/kne    **License:** Apache-2.0    **Language:** Go

## TL;DR
Infrastructure for emulating complex network topologies using Kubernetes and containers. Supports multi-vendor device emulation with gRPC-based topology management.

## What it provides
network-topology-emulation, multi-vendor-device-emulation, gnmi-server, grpc-topology-management, ospf-emulation, topology-mutation, bgp-emulation, kubernetes-network-lab, isis-emulation, config-mutation, virtual-network-node, openconfig-support

## What it needs
k8s-cluster, kubectl, helm, vendor-container-images, linux-kernel-5.4+, metallb-or-loadbalancer, ondatra-test-framework

## Protocols
BGP, IS-IS, OSPF, OpenConfig, gNMI, gRPC, LACP (port aggregation), APS (Automatic Protection Switching)

## Capability
KNE is a containerized network emulation framework built on Kubernetes that enables testing of network control planes using vendor-supplied device images without physical hardware. It exposes a standard gRPC interface for topology management and supports multi-vendor device emulation across a Kubernetes cluster. Topologies are defined declaratively using custom resource definitions and managed through a CLI tool or programmatically via the topology manager API.

## Routing Protocols

- BGP, IS-IS, and OSPF are supported for control plane testing across emulated devices
- OpenConfig, gNMI, and gRPC interfaces are available for device configuration and telemetry

## Link and Port Features

- LACP-based port aggregation is supported for multi-link emulation
- Automatic Protection Switching is available for resilience scenario testing
- Data plane connectivity between pods is handled by a per-host topology agent

## Measurement and Observability

- Transceiver state emulation is available on emulated devices
- Optical characteristics can be emulated on data plane wires
- Usage metrics reporting is supported but disabled by default

## Configuration

- Pod boot initial configuration can be applied at topology creation time
- Each pod can be exposed as an in-cluster or external service
- Topology creation and teardown are managed via CLI or gRPC API

## Constraints

- No native fault injection or traffic impairment primitives are built into the framework
- No built-in traffic generation capability; external tools are required for traffic workloads
- No packet capture or flow measurement is included; observability depends on vendor container capabilities
- Network devices must be provided as vendor-supplied container images; no built-in software router is available
- A running Kubernetes cluster is a prerequisite; there is no alternative deployment path

## Constraints / What it can't do
- No native Ethernet device exposure — Linux does not understand associated control messages, requiring the topology agent workaround
- Network devices must be vendor-supplied container images; no built-in software router is provided
- Requires a running Kubernetes cluster (kind or cloud-based) as a prerequisite
- Data plane emulation fidelity is limited by the vendor container implementation, not enforced by KNE itself
