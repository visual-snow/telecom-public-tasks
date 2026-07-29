# ETSI Open Source MANO (OSM)

**Repo:** https://osm.etsi.org/gitweb    **License:** Apache-2.0    **Language:** Python

## TL;DR
ETSI-hosted project providing an open source NFV Management and Orchestration (MANO) software stack aligned with ETSI NFV standards. Supports cloud-native orchestration with Docker-based deployment.

## What it provides
vnf-lifecycle-management, vnf-onboarding, nbi-sol005-api, web-dashboard, config-mutation, resource-orchestrator, policy-management, vnf-monitoring, cloud-native-orchestration, network-service-orchestration, nfv-mano-orchestration, multi-vim-support

## What it needs
mongodb, kafka, kubernetes-cluster, openstack-endpoint, docker-compose-v2, linux-host

## Protocols
SOL005 (Os-Ma-nfvo) — NBI API for NS lifecycle and VNF package management, SOL006 — YANG-based NSD/VNFD information model (OSM IM), SOL002 / SOL003 — Ve-Vnfm interfaces for VNF lifecycle (via LCM), Juju remote procedure calls — VCA communication with charms, Prometheus remote-write / scrape — metrics collection, Kafka — internal event bus between OSM microservices, gRPC — inter-service communication for some modules, OpenStack REST APIs (Nova, Neutron, Cinder, Glance, Heat), Kubernetes API — for KNF (Kubernetes-based NF) orchestration, Helm v3 — packaging and deployment of KNFs on Kubernetes

## Capability
## ETSI Open Source MANO (OSM)

OSM is an ETSI-hosted, Apache-licensed NFV Management and Orchestration stack that implements the ETSI NFV MANO architecture. It orchestrates the full lifecycle of Virtualised Network Functions (VNFs) and Network Services across heterogeneous cloud and container infrastructure. The platform does not include a built-in SDN controller, fault-injection framework, or VNF package validator.

### Orchestration and Lifecycle Management

- Instantiate, scale, heal, and terminate Network Services and VNFs through a SOL005-aligned northbound API
- Allocate compute, network, and storage resources across multiple VIM backends including OpenStack and Kubernetes
- Manage Kubernetes-native network functions using Helm-based packaging

### Configuration Management

- Deliver Day-1 configuration to VNFs via Juju charms attached to descriptors
- Execute Day-2 operational primitives against running VNFs through the northbound API
- Override Helm values at instantiation time for Kubernetes-based network functions
- Enforce multi-tenant access control through role-based project and user scoping

### Monitoring and Policy

- Collect VNF and VIM telemetry and aggregate metrics at the orchestration layer
- Drive autoscaling decisions from threshold-based rules defined in VNF descriptors
- Trigger self-healing workflows automatically or manually via policy enforcement
- Expose orchestration-layer metrics for external scraping

### Fault Simulation (Limited)

- Rebuild or migrate virtual deployment units to exercise failure-recovery workflows
- Manually trigger healing policies to validate self-healing paths
- No native chaos or fault-injection module is included

### Constraints

- Day-2 configuration primitives require outbound access to a Juju controller; environments without this access lose Day-2 capability entirely
- Multi-site WAN stitching requires an external SDN controller; OSM does not bundle one
- Helm v3 is required for Kubernetes network function support; Helm v2 is unsupported
- SOL004 VNF package format validation requires external tooling; OSM does not ship a native validator
- OpenVIM and VMware vCloud Director VIM drivers are deprecated and may be removed in future releases

## Constraints / What it can't do
- Release NINETEEN is the current stable version as of early 2026; older releases are unsupported and may lack SOL006 YANG model features
- VCA (Juju) is a hard runtime dependency for Day-2 config primitives; environments without outbound Juju controller access lose Day-2 capability
- OpenVIM and VMware vCloud Director VIM drivers are deprecated and may be removed in future releases
- OSM does not natively implement SOL004 (VNF package format) validation tooling — external validators are required
- Kubernetes KNF support requires Helm v3; Helm v2 deployments are unsupported
- Multi-site WAN stitching via WIM requires a compatible SDN controller (e.g., ONOS, ODL); OSM does not include one
