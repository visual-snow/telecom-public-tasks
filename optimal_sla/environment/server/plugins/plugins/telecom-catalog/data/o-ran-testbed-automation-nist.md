# O-RAN Testbed Automation (NIST)

**Repo:** https://github.com/usnistgov/o-ran-testbed-automation    **License:** NIST Fair Use    **Language:** Shell

## TL;DR
Automation tool for deploying 5G Open RAN (O-RAN) testbeds from NIST Wireless Networks Division. Integrates OAI RAN, 5G core, and RIC components.

## What it provides
5g-gnb-simulation, ngap-interface, osc-ric-integration, flexric-integration, near-rt-ric, oai-ran-integration, config-mutation, xapp-testing-environment, 5g-ue-simulation, multi-component-orchestration, o-ran-testbed-automation, e2ap-interface, e2sm-rc-control, 5g-core-deployment, reproducible-testbed-deployment, e2sm-kpm-monitoring

## What it needs
linux-kernel-5.4+, docker-engine, docker-compose, sctp-support, bare-metal-or-vm-host, sufficient-cpu-cores, high-memory-host

## Protocols
5G NR, E2AP, E2SM-KPM, E2SM-RC, NGAP, O-RAN

## Capability
# O-RAN Testbed Automation (NIST)

This environment deploys and configures a software-based 5G Open RAN research testbed following NIST TN 2311 blueprints, supporting both bare-metal and virtualized installations. It integrates a 5G core, one or two gNodeB implementations, Near-RT and Non-RT RICs, and a set of xApps into a reproducible end-to-end testbed. It does not include RF hardware or SDR integration, fault injection, or traffic impairment capabilities.

## RAN and Core Components

- Two gNodeB options: srsRAN and OpenAirInterface, selectable per scenario
- Two UE software options, compatible with the respective gNodeB selections
- Open5GS 5G core for full control and user plane processing
- FlexRIC as an alternative RIC stack when paired with the OAI gNodeB

## Intelligent RAN Control

- O-RAN SC Near-RT RIC (Kubernetes-based) supporting E2AP, E2SM-KPM, and E2SM-RC service models
- O-RAN SC Non-RT RIC available as a minimal prototype (no rApp support)
- KPM Monitor, Traffic Steering, QoE Predictor, Cell Anomaly Detection, and RIC Control xApps pre-integrated
- Hello World xApps available in Go, Python, and Rust for development reference

## Observability

- KPM metrics collected across MAC, RLC, PDCP, and GTP layers
- Metrics include PRB allocation, RSRP, UE throughput, RLC delay, and KPM indication latency
- Grafana dashboards for real-time KPM visualization
- Network flow visibility via Cilium Hubble UI
- Metric export to console, CSV, or InfluxDB

## Lifecycle Management

- Idempotent installer resumes from the point of interruption on failure
- Single-command startup, status check, and shutdown scripts
- Software versions pinned via a locked commit manifest

## Constraints

- Requires Ubuntu 20.04, 22.04, or 24.04 LTS; no other operating system is supported
- Minimum 57 GB storage, 6 GB RAM, and 2 CPU cores; 6 or more cores recommended for stable operation
- Stable internet access is required throughout installation; interruption requires a full restart
- Near-RT RIC runs in Kubernetes and may enter a crash loop if hardware resources are insufficient
- Non-RT RIC is a minimal prototype with no rApp support
- Not all component pairings are verified; only combinations documented in the official diagrams are confirmed to interoperate

## Constraints / What it can't do
- Requires Ubuntu 20.04, 22.04, or 24.04 LTS only — no other OS supported
- Minimum hardware: 57 GB storage, 6000 MB RAM, 2 CPU cores (6+ recommended)
- Stable internet required during installation; interruption requires full restart
- Non-RT RIC is a minimal prototype with no rApp support
- Near-RT RIC runs in Kubernetes and may enter CrashLoopBackOff if resources are insufficient
- Not all component combinations are supported — verified connectivity documented in diagrams only
- No docker-compose.yml present; orchestration is via Kubernetes (Near-RT RIC) and bare-process scripts
