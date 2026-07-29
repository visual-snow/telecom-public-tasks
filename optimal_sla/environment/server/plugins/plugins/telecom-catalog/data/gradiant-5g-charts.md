# Gradiant 5G Charts

**Repo:** https://github.com/gradiant/5g-charts    **License:** Apache-2.0    **Language:** Smarty

## TL;DR
Helm charts for 5G technologies including Open5GS, UERANSIM, srsRAN, PacketRusher, and OAI gNB. Automatically built and pushed to DockerHub via GitHub Actions.

## What it provides
ran-simulator-ueransim, ran-simulator-packetrusher, scp-service-communication-proxy, lte-core, automated-testing-pipeline, config-mutation, 5g-nr-stack, helm-chart-deployment, dockerhub-images, ran-simulator-oai-gnb, 5g-core-open5gs, multi-ran-integration, ran-simulator-srsran

## What it needs
k8s-cluster, helm-cli, sctp-support, mongodb, linux-kernel-5.4+, kubectl

## Protocols
5G NR (SA mode), GTP-U (port 2152, N3 user-plane tunneling), LTE / 4G (via srsRAN 4G and Open5GS EPC charts), NAS (Non-Access Stratum, UE registration and session management), NGAP (N2 control plane, AMF–gNB, port 9487 for PacketRusher), PFCP (N4 SMF–UPF session management), S1AP (LTE control plane, MME–eNB), SBI (HTTP/2-based 5G Service-Based Interface between NFs), ZMQ (virtual RF transport for software-only RAN simulation)

## Capability
Gradiant 5G Charts is a collection of Helm charts maintained by Gradiant for its Lab5G platform, packaging deployable 5G and 4G network functions and simulators on Kubernetes. It supports both standalone 5G core deployments and LTE/EPC setups, with interchangeable core and RAN components drawn from Open5GS, Free5GC, UERANSIM, srsRAN, PacketRusher, and OpenAirInterface.

## Core Network Functions

- Open5GS 5G SA core, including AMF, SMF, UPF, UDM, UDR, AUSF, PCF, NRF, NSSF, BSF, SCP, and SEPP
- Free5GC 5G SA core with equivalent network function coverage and a subscriber management WebUI
- Open5GS EPC components (HSS, MME, PCRF, SGWC, SGWU) for 4G/LTE deployments
- MongoDB as a shared datastore for both Open5GS and Free5GC subscriber data
- Subscriber provisioning via an init container using add, add-with-APN, and add-with-slice subcommands

## RAN Simulators and Radio Access

- UERANSIM gNodeB and UE simulators for 5G SA, with configurable UE count for multi-UE scenarios
- srsRAN 5G gNB with support for real RF hardware via UHD/USRP or software-only operation over virtual RF transport
- srsRAN 4G eNodeB and UE charts for LTE scenarios, with hardware or virtual RF options
- OpenAirInterface gNB supporting Ettus USRP hardware via a Kubernetes device plugin
- OpenAirInterface eNodeB for 4G RAN coverage

## Load Testing and Traffic Generation

- PacketRusher multi-UE 5G load tester with configurable UE identity, data network name, and gNB parameters
- iperf3 sidecar for active throughput and latency measurements between UE and data network

## Protocols

- 5G NR in Standalone mode; NAS for UE registration and session management
- NGAP for N2 control-plane signaling between AMF and gNB
- GTP-U for N3 user-plane tunneling
- PFCP for N4 session management between SMF and UPF
- SBI using HTTP/2 for communication between 5G core network functions
- S1AP for LTE control-plane signaling; ZMQ virtual RF transport for software-only RAN simulation

## Observability

- PacketRusher exposes an optional Prometheus metrics endpoint with ServiceMonitor and VictoriaMetrics scrape support
- srsRAN 5G ships a monitor sidecar for metrics scraping
- Kubernetes liveness and readiness probes on srsRAN 5G provide health signals
- Open5GS and Free5GC WebUIs provide subscriber and session visibility

## Configuration

- MCC/MNC defaults to 999/70; TAC defaults to 0x0001; slice SST defaults to 1 with SD 0x111111 — all overridable per chart
- AMF hostname, RF device driver, sample rate, downlink ARFCN, band, channel bandwidth, subcarrier spacing, and TX/RX gain are tunable
- UERANSIM UE authentication uses Ki, OPC/OP, and MSISDN; PacketRusher UE identity uses MSIN, key, and OPC

## Constraints

- All charts require a running Kubernetes cluster; no Docker Compose or bare-metal deployment path is provided
- Charts with real RF capability or load-testing functions require privileged pod security context and NET_ADMIN capability, which clusters enforcing restricted Pod Security Admission will block
- SBI communication between core network functions is plain HTTP/2 with no built-in inter-NF encryption or service mesh
- No built-in observability stack is included; Prometheus and Grafana must be deployed separately to collect metrics
- No packet capture or PCAP tooling is bundled in any chart
- srsRAN 5G has a 600-second startup probe initial delay, making automated readiness checks slow in CI pipelines
- MongoDB authentication is disabled by default, making the datastore unsuitable for production use without additional hardening

## Constraints / What it can't do
- Kubernetes-only deployment: all charts require a running Kubernetes cluster; no Docker Compose is provided
- Linting and install testing require Docker and kubernetes-in-docker (kind); not runnable on bare metal without a K8s cluster
- srsran-5g and packetrusher require privileged pod security context and NET_ADMIN capability; clusters with restricted PSP/PSA will block deployment
- OAI gNB requires the Ettus USRP Kubernetes device plugin for hardware RF; unavailable in software-only environments
- Open5GS and Free5GC depend on MongoDB (bitnami/mongodb ~18.0.5); MongoDB auth is disabled by default, unsuitable for production
- Charts are published as OCI artifacts on DockerHub (registry-1.docker.io/gradiant); Helm OCI support (helm 3.8+) is required
- No built-in inter-chart service mesh or encryption between NFs; SBI communication is plain HTTP/2
- srsran-5g startup probe has a 600-second initial delay, making automated readiness checks slow in CI pipelines
