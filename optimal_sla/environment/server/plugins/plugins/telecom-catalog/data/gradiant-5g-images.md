# Gradiant 5G Images

**Repo:** https://github.com/gradiant/5g-images    **License:** Apache-2.0    **Language:** Shell

## TL;DR
Dockerfiles for building Cloud-Native Network Function (CNF) container images for the Gradiant Lab5G platform, focused on 5G and evolvable to 6G.

## What it provides
5g-core-amf, 5g-core-smf, 5g-core-upf, 5g-ran-gnb, cnf-container-images, dockerfile-build-pipeline, cloud-native-network-functions

## What it needs
docker-build-environment, k8s-cluster, 5g-charts-helm, container-registry, sctp-support

## Protocols
5G NR (New Radio) over simulated RF, N2 (AMF–gNB control plane, NGAP), N3 (UPF–gNB user plane, GTP-U, port 2152), SBI (Service-Based Interface, HTTP/2) between 5GC NFs, NAS (Non-Access Stratum) via UERANSIM/PacketRusher, GTP-U tunneling (upf privileged mode, /dev/ogstun tun device), MongoDB wire protocol (DB_URI env var)

## Capability
This sandbox provides a collection of containerized Cloud-Native Network Functions for building end-to-end 5G (and 4G/EPC) testbeds, maintained by Gradiant for its Lab5G platform. It supports two complete 5G core stacks — Open5GS and free5GC — alongside simulated radio access network components, enabling realistic mobile network emulation without physical radio hardware. Deployments range from a single base station with a handful of user devices to multi-slice, dual-base-station configurations.

## 5G Core Network Functions

- Full Open5GS core stack including access and mobility management, session management, user plane, network repository, authentication, unified data management, policy control, and network slice selection functions
- Full free5GC core stack with equivalent network function coverage
- Subscriber management web interfaces for both core stacks
- A shared document database for subscriber and session state

## Radio Access Network Simulation

- UERANSIM simulated 5G base station and user equipment, supporting multiple simultaneous UE tunnels per container
- PacketRusher simulated base station and UE with virtual routing and forwarding isolation per subscriber
- srsRAN support for both 4G and 5G configurations, including hardware-attached deployments with Ettus USRP radios

## Protocols and Interfaces

- 5G NR over simulated radio frequency
- N2 control plane (NGAP) between access management and base station
- N3 user plane (GTP-U tunneling) between user plane function and base station
- Service-Based Interface (HTTP/2) between 5G core network functions
- Non-Access Stratum signaling via simulated UE components

## Traffic and Measurement

- End-to-end UE connectivity verified via ping and traceroute over simulated tunnel interfaces
- Throughput measurement via a bandwidth testing tool executed within per-subscriber virtual routing contexts
- Multiple simultaneous UE tunnels observable as separate network interfaces

## Configuration

- Mobile country and network codes, tracking area code, and slice parameters set via environment variables
- UE credentials (key, operator code, IMSI, MSISDN) and APN/DNN configured per container
- AMF and base station addresses resolved by hostname within the deployment network
- Network and user plane bind interfaces selectable by name or explicit IP
- NAT on the user plane function can be disabled; SMF configuration overridable via volume mount
- Multi-UE count controlled by a flag on the UE container command

## Deployment Modes

- Single or dual base station with one or two network slices
- PacketRusher mode with VRF-based subscriber isolation
- Open5GS with OAI CN5G and UERANSIM
- Open5GS or free5GC with UERANSIM
- Open5GS with srsRAN (4G or 5G), including USRP hardware variants
- IMS stack integrated with Open5GS and srsRAN

## Fault Injection

- Individual network function containers can be stopped independently to simulate NF outages
- No dedicated fault injection tooling is included

## Constraints

- The user plane function container must run in privileged mode with access to a kernel TUN device on the host
- PacketRusher requires a host with a GTP kernel module and a privileged container
- USRP-based deployments require physical Ettus USRP hardware attached to the host machine
- Subscriber registration is a manual prerequisite that must be completed before any UE can attach
- Multi-slice operation requires manual override of NSSF and AMF configuration files via volume mounts
- No observability stack, automated provisioning, or traffic shaping is included

## Constraints / What it can't do
- UPF container must run privileged (privileged: true, cap_add: all) and requires access to /dev/ogstun tun device on the host
- PacketRusher requires Ubuntu 20.04 host with gtp5g kernel module installed and privileged container mode
- USRP-based deployments (OAI, srsRAN with hardware) require physical Ettus USRP hardware attached to host
- Subscriber registration is a manual prerequisite step (register_subscriber.sh or populate container) before UEs can attach
- free5GC deployment uses docker-compose v2.4 (legacy syntax); Open5GS uses v3
- Multi-slice operation requires manual override of NSSF and AMF YAML configuration files via volume mounts
