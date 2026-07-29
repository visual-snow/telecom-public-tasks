# open5gs-k8s

**Repo:** https://github.com/niloysh/open5gs-k8s    **License:** unknown    **Language:** YAML/Shell

## TL;DR
Kubernetes manifest files for deploying Open5GS as microservices with multi-slice support, Monarch monitoring integration, and UERANSIM.

## What it provides
ran-simulation, 5g-core-nrf, kubernetes-native-deployment, microservices-5g-core, multi-slice-support, 5g-core-udm, 5g-core-pcf, monitoring-integration, network-slicing, 5g-core-udr, pfcp-session-management, gtp-u-tunneling, 5g-core-ausf, config-mutation, 5g-core-amf, 5g-core-nssf, 5g-core-bsf, 5g-core-smf, sbi-rest-api, 5g-core-upf, ueransim-integration

## What it needs
k8s-cluster, multus-cni, mongodb, helm, kubectl, linux-kernel-5.4+, sctp-support, persistent-volume-provisioner

## Protocols
NAS (Non-Access Stratum, over N1), NGAP/SCTP (N2 interface, gNB-AMF, port 38412), GTP-U (N3 interface, gNB-UPF user plane), PFCP (N4 interface, SMF-UPF control plane), SBI/HTTP2 (5G Service Based Interface between NFs via SCP), SCTP (transport for NGAP)

## Capability
This sandbox deploys a complete 5G core network using Open5GS on Kubernetes, with each network function running as a separate microservice. It includes simulated radio access network components that generate real registration, session, and data-plane traffic against the core. Multi-slice support is built in, allowing configuration of independent network slices with dedicated session and user-plane functions per slice.

## Core Network Functions
- Access and Mobility Management (AMF) handles UE registration, authentication coordination, and mobility
- Session Management (SMF) establishes and manages PDU sessions, one instance per slice
- User Plane Function (UPF) forwards user traffic and terminates GTP tunnels, one instance per slice
- Network Repository Function (NRF) provides service discovery for all network functions
- Authentication Server Function (AUSF) and Unified Data Management (UDM) handle subscriber authentication
- Unified Data Repository (UDR) stores subscriber profiles and policies
- Policy Control Function (PCF) enforces session and access policies
- Network Slice Selection Function (NSSF) routes registration requests to the correct slice
- Service Communication Proxy (SCP) brokers HTTP/2 service-based interface calls between functions
- MongoDB stores subscriber records and network function profiles

## Radio Access Simulation
- Simulated base station (gNB) connects to the AMF over the N2 interface using NGAP
- Simulated user equipment (UE) instances register with the core and establish data sessions
- Two UE instances are active by default; additional UEs require manifest changes or use of the multi-slice deployment generator

## Observability
- AMF exposes Prometheus metrics for monitoring registration and session counters
- Optional Monarch overlay enables per-slice monitoring through a dedicated metrics overlay
- Per-pod log streaming is available for each network function in real time
- Packet capture on the UPF tunnel interface allows inspection of user-plane GTP traffic

## Configuration
- Each network function is configured via a dedicated ConfigMap holding its YAML configuration file
- Default deployment uses two network slices identified by S-NSSAIs with distinct slice differentiators
- Slice count and per-slice resources are adjustable through a generation script driven by a single config file
- Subscriber data is managed through a web UI or command-line scripts against the MongoDB store
- Kustomize overlays support standard, metrics, node-selector, and demo deployment variants

## Constraints
- Requires Ubuntu 22.04 LTS; the Kubernetes manifests are not directly usable on macOS or Windows hosts
- Requires Kubernetes with Multus CNI and OVS-CNI pre-configured, and OVS bridges for the N2, N3, and N4 interfaces must exist before deployment
- Minimum hardware is 2 vCPUs, 4 GB RAM, and 40 GB disk
- No fault injection, chaos tooling, or automated traffic generation beyond basic connectivity tests is included
- No pre-built Grafana dashboards are included; Monarch integration for visualization is external to the repository

## Constraints / What it can't do
- Requires Ubuntu 22.04 LTS (Ubuntu 20.04 also supported); macOS and Windows users must provision an Ubuntu VM — Kubernetes manifests are not directly usable on macOS/Windows hosts
- Requires Kubernetes v1.28 with Multus CNI and OVS-CNI pre-configured (via testbed-automator); OVS bridges n2, n3, n4 must exist before deployment
- Minimum hardware: 2 vCPUs, 4 GB RAM, 40 GB disk; single-node or multi-node K8s both supported
- Two SMF/UPF instances are deployed by default (one per slice); sharing NFs like AMF across slices is by design
- srsRAN integration requires both AMF and gNB on n3network instead of n2network due to srsRAN constraints
