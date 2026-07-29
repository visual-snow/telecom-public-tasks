# Open5GS

**Repo:** https://github.com/open5gs/open5gs    **License:** AGPL-3.0    **Language:** C

## TL;DR
C-language open source implementation of 5G Core (5GC) and EPC for LTE/NR networks, conforming to 3GPP Release-17. Mature, widely-used project with both 4G and 5G support.

## What it provides
multi-compose-stack, 4g-epc-sgw, gtp-c-plane, pfcp-endpoint, ngap-endpoint, 5g-core-nrf, s1ap-endpoint, 4g-epc-pgw, 5g-core-udm, dual-mode-4g-5g-core, 5g-core-pcf, diameter-server, 5g-core-udr, nas-5gs-stack, gtp-u-plane, 4g-epc-pcrf, subscriber-management, config-mutation, 5g-core-amf, 4g-epc-mme, 5g-core-nssf, 5g-core-bsf, 4g-epc-hss, 5g-core-smf, sbi-rest-api, 5g-core-upf, 5g-core-ausf

## What it needs
mongodb, sctp-support, linux-kernel-5.4+, tun-tap-kernel-module, ip-forwarding-enabled

## Protocols
Diameter (S6a, Gx, Gy — 4G EPC), GTP-C (S11, S5/S8 — 4G EPC), GTP-U (user plane tunneling), NAS (Non-Access Stratum — LTE), NAS-5GS (Non-Access Stratum — 5G NR), NGAP (NG Application Protocol — N2 interface), PFCP (Packet Forwarding Control Protocol — N4 interface), S1AP (S1 Application Protocol — 4G eNB interface), SBI (Service Based Interface — HTTP/2 REST, 5G NFs), SCTP (transport for S1AP, NGAP), GTPv1-U / GTPv2-C

## Capability
# Open5GS

Open5GS is an open-source implementation of a 5G Core (5GC) and 4G Evolved Packet Core (EPC), written in C and compliant with 3GPP Release-17. It covers both 5G Standalone and 4G LTE deployments, providing all standard core network functions in a single integrated stack. It does not include a RAN emulator, UE simulator, traffic generator, IMS/VoLTE support, or a charging system.

## Network Functions

- Full 5G SA core: AMF, SMF, UPF, NRF, SCP, SEPP, AUSF, UDM, UDR, PCF, NSSF, BSF
- Full 4G EPC: MME, SGW-C/U, PGW-C/U, HSS, PCRF
- NSA (Non-Standalone) partial support via EPC coexistence

## Protocols

- 5G control plane: NGAP (N2), NAS-5GS, PFCP (N4), SBI (HTTP/2 REST)
- 4G control plane: S1AP, NAS-LTE, GTP-C, Diameter (S6a, Gx, Gy)
- User plane: GTP-U tunneling (kernel TUN device)

## Configuration

- Each network function is configured independently via YAML files
- Subscriber records are provisioned through a web UI backed by MongoDB
- Network slices (S-NSSAI, TAI), APNs/DNNs, and IP pools are all configurable
- IPv4 and IPv6 dual-stack supported in the user plane

## Observability

- Per-NF logging with configurable verbosity levels
- Subscriber session state and data usage queryable through the web UI
- Subscriber records accessible via standard MongoDB tooling
- No built-in Prometheus or metrics endpoint

## Fault Injection

- Individual network functions can be stopped and restarted independently to simulate NF failures
- Network-level faults (packet loss, delay, drops) can be introduced via Linux traffic control and firewall rules against GTP-U or SBI interfaces
- SCTP multi-homing failures can be simulated by manipulating network namespaces or dropping SCTP packets

## Constraints

- Requires a Linux host with TUN/TAP device access and the NET_ADMIN capability; does not run natively on macOS or Windows
- MongoDB is the only supported subscriber data store; no SQL or alternative backend is available
- No built-in RAN emulator — an external software RAN (e.g., srsRAN, UERANSIM) is required to form a complete testbed
- User plane throughput is limited to kernel-space GTP-U via TUN device; DPDK or hardware-accelerated fast-path is not included
- Licensed under GNU AGPL v3.0; commercial use requires a separate license

## Constraints / What it can't do
- Requires Linux host with TUN/TAP device support and NET_ADMIN capability; does not run on macOS or Windows natively
- MongoDB is the only supported subscriber data store; no SQL or alternative backend
- No built-in RAN emulator — requires an external gNB/eNB or software RAN (e.g., srsRAN, UERANSIM) to form a complete testbed
- UPF data plane is kernel-space GTP-U via TUN device, not DPDK; throughput is limited compared to hardware-accelerated deployments
- Licensed under GNU AGPL v3.0 — commercial use requires a separate commercial license from NewPlane
