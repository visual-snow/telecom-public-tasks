# free5GC

**Repo:** https://github.com/free5gc/free5gc    **License:** Apache-2.0    **Language:** Go

## TL;DR
Open source 5G core network implementing 3GPP Release 15 and beyond, written in Go. A Linux Foundation project with strong academic roots.

## What it provides
nas-protocol-handling, 5g-core-nrf, web-dashboard, 5g-core-udm, 5g-core-pcf, 5g-core-udr, multi-service-compose-stack, pfcp-session-management, gtp-u-tunneling, subscriber-management, ngap-interface, config-mutation, 5g-core-amf, 5g-core-nssf, 5g-core-smf, 5g-core-n3iwf, sbi-rest-api, 5g-core-upf, 5g-core-ausf

## What it needs
mongodb, linux-kernel-5.4+, sctp-support, gtp5g-kernel-module, docker-compose-v2

## Protocols
NAS (Non-Access Stratum) — UE-to-AMF signaling, NGAP (NG Application Protocol) — RAN-to-AMF N2 interface, PFCP (Packet Forwarding Control Protocol) — SMF-to-UPF N4 interface, GTP-U (GPRS Tunneling Protocol User Plane) — user-plane tunneling on N3/N9, SBI (Service Based Interface) — HTTP/2-based inter-NF REST APIs, SCTP — transport for NGAP, TLS — optional SBI security

## Capability
# free5GC Sandbox Capabilities

free5GC is an open-source 5G core network implementation conforming to 3GPP Release 15 and later, written in Go. It provides the full set of standard 5G core network functions and is intended for research, development, and testing of 5G infrastructure. It does not include a radio access network (RAN), a packet capture stack, an observability stack, or IMS/VoNR support.

## Core Network Functions

- Access and Mobility Management (AMF), Session Management (SMF), and User Plane (UPF) functions
- Authentication (AUSF), subscriber data management (UDM, UDR), and policy control (PCF)
- Network slice selection (NSSF), network function repository (NRF), and charging (CHF)
- Non-3GPP interworking via N3IWF and Trusted Non-3GPP Gateway (TNGF)
- Web-based subscriber management console backed by MongoDB

## Protocols and Interfaces

- NAS signaling between UE and AMF; NGAP over SCTP for RAN-to-AMF (N2 interface)
- PFCP for SMF-to-UPF control (N4); GTP-U tunneling for user-plane traffic (N3/N9)
- HTTP/2-based Service Based Interface (SBI) for inter-NF communication; optional TLS

## Configuration and Traffic Steering

- Per-network-function YAML configuration for all NFs
- Network slice definitions managed through NSSF and SMF configuration
- Multi-UPF topology and Uplink Classifier (ULCL) mode for traffic path selection
- Subscriber provisioning via web console or direct database insertion

## Observability and Testing

- Per-NF logging to stdout or file with configurable log levels
- Test coverage for multi-UPF and ULCL scenarios
- No built-in metrics exporter or Prometheus endpoint

## Constraints

- Requires a Linux kernel with the GTP5G module loaded on the UPF host; does not run natively on macOS or Windows
- The UPF requires kernel 5.4 or later and privileged host networking; standard container isolation is not sufficient
- No RAN is included — a separate gNodeB simulator such as UERANSIM must be supplied to exercise the full attach-to-data-plane flow
- MongoDB is a hard runtime dependency; no alternative data store is supported
- N3IWF requires a dedicated network interface and kernel IPsec support, making it difficult to sandbox

## Constraints / What it can't do
- Requires Linux kernel with GTP5G kernel module loaded on UPF host; does not run on macOS or Windows natively
- UPF (go-upf) requires kernel 5.4+ with gtp5g module; incompatible with standard container runtimes without --privileged and host networking
- No built-in RAN — requires a separate gNodeB simulator (e.g., UERANSIM) to exercise the full stack
- MongoDB is a hard runtime dependency; no alternative data store supported
- SBI interfaces use plain HTTP/2 by default; TLS mutual auth requires manual certificate provisioning
- N3IWF requires a separate network interface and IPsec support; not easily sandboxed
