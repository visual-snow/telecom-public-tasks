# towards5gs-helm

**Repo:** https://github.com/orange-opensource/towards5gs-helm    **License:** Apache-2.0    **Language:** Smarty/Docker

## TL;DR
Helm charts by Orange for one-click deployment of a complete 5G system (RAN + SA core) on Kubernetes, using free5GC and UERANSIM.

## What it provides
5g-core-upf, 5g-core-nrf, web-dashboard, 5g-core-udm, helm-chart-deployment, 5g-core-pcf, 5g-core-udr, ue-simulator, pfcp-session-management, 5g-ran-simulator, ngap-interface, config-mutation, 5g-core-amf, 5g-core-nssf, 5g-core-smf, sbi-rest-api, cloud-native-5g, gtp-u-dataplane, n3iwf-untrusted-access, 5g-core-ausf

## What it needs
k8s-cluster, helm3, multus-cni, mongodb, linux-kernel-5.4+, sctp-support, container-registry-access

## Protocols
GTP-U (GPRS Tunneling Protocol User Plane — UPF data path), NAS (Non-Access Stratum — UE to AMF), NGAP (NG Application Protocol — gNB to AMF), PFCP (Packet Forwarding Control Protocol — SMF to UPF), SBI (Service-Based Interface over HTTP/2 — between core NFs)

## Capability
The towards5GS Helm Charts repository, maintained by Orange, provides Helm charts for deploying a complete 5G Standalone core network on Kubernetes using Free5GC and UERANSIM. It bundles every major 5G network function as a reusable chart, enabling cloud-native 5G research and integration testing without physical radio hardware. Deployment is a single Helm install that brings up both the core and a simulated RAN simultaneously.

## Core Network Functions

- Access and Mobility Management Function handles UE registration and mobility
- Session Management Function controls PDU session establishment and UPF association
- User Plane Function forwards user traffic through GTP tunnels
- Supporting core functions cover network repository, authentication, subscriber data, policy, and slice selection

## RAN Simulation

- Simulated base station connects to the AMF over the NGAP interface
- Simulated user equipment performs NAS registration, authentication, and PDU session setup
- End-to-end data path exercises GTP-U tunneling between the simulated RAN and UPF

## Protocols Exercised

- NAS carries signaling between the simulated UE and AMF
- NGAP carries signaling between the simulated base station and AMF
- PFCP carries session rules between SMF and UPF
- GTP-U carries user-plane traffic through the data path
- Service-Based Interfaces over HTTP/2 interconnect all core network functions

## Configuration Surface

- Each network function exposes its own values file for PLMN, TAC, and slice identifiers
- Subscriber identity, security keys, and slice subscriptions are set in the UE simulator values
- Secondary network interfaces are declared via Multus CNI network attachment definitions
- GTP tunnel handling is configured through a kernel module on worker nodes

## Constraints

- Multus CNI must be installed on the cluster before deployment; without it, secondary interfaces required by the UPF and simulated RAN cannot be created
- The GTP tunneling kernel module must be loaded on every worker node that will run the UPF
- Only 5G Standalone mode is supported; Non-Standalone mode with an LTE anchor is not available
- No observability stack is included; metrics, tracing, and dashboards must be added separately
- No fault injection or traffic generation tooling is provided beyond the built-in UE simulator

## Constraints / What it can't do
- Requires Multus CNI plugin installed on the Kubernetes cluster for multiple network interfaces
- Requires gtp5g kernel module loaded on worker nodes for GTP-U tunnel support
- Targets Kubernetes only — no docker-compose or bare-metal deployment path provided
- UERANSIM simulates UE/gNB; no real UE or radio hardware integration
