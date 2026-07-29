# srsRAN Project (5G)

**Repo:** https://github.com/srsran/srsran_project    **License:** AGPL-3.0    **Language:** C++

## TL;DR
Open source O-RAN 5G CU/DU solution from Software Radio Systems (SRS). Complete 5G RAN with L1/2/3 implementation, supports both real SDR hardware and ZMQ-based RF simulation.

## What it provides
5g-gnb, 5g-cu, 5g-du, o-ran-e2-interface, f1ap-interface, e1ap-interface, ngap-interface, zmq-rf-simulation, phy-layer-simulation, 5g-nr-phy, fapi-interface, gtp-u-tunneling, sctp-transport, docker-compose-stack, sdr-hardware-support

## What it needs
5g-core-network, sctp-support, linux-kernel-5.4+, open5gs-or-compatible-5gc, zmq-library, uhd-or-sdr-driver

## Protocols
5G NR, E1AP, E2AP, F1AP, FAPI, GTP-U, NGAP, SCTP

## Capability
# Sandbox Capabilities

The sandbox provides an open-source 5G RAN stack (srsRAN Project) paired with a 5G core network. It covers the full CU/DU layer stack — control plane, user plane, and physical-to-network layers — operating in RF simulation mode with no physical radio hardware. No UE simulator and no traffic generation tools are included.

Two deployment modes:
- Monolithic gNB: the CU and DU run as a single combined process, simplifying configuration.
- Split architecture: CU-CP, CU-UP, and DU run as separate instances, reflecting real disaggregated RAN deployments.

## RAN Architecture

- Full CU/DU stack is available, including control-plane and user-plane centralized units plus the distributed unit.
- Both Split-7.2 and Split-8 fronthaul configurations are supported.
- The RAN connects to the 5G core over standard interfaces: NGAP toward the AMF, GTP-U for user-plane tunneling.
- Inter-component interfaces (E1AP between CU-CP and CU-UP, F1AP between CU and DU) are active in split mode.

## RF Simulation

- RF is simulated using ZMQ-based virtual radio — no SDR hardware is required.
- The simulation allows RAN bring-up and protocol-layer testing without physical spectrum.

## Configuration

- The gNB is configured via a single YAML file covering AMF connectivity, cell parameters, and architecture selection.
- Architecture mode (monolithic vs. split) and fronthaul split (7.2 vs. 8) are selected at configuration time.
- AMF address and core connectivity parameters are adjustable per deployment.

## Constraints

- No UE simulator is bundled — a separate UE emulator must be provided externally to complete an end-to-end path.
- No built-in metrics export or KPI collection is available; RAN-side performance observability is absent.
- No fault injection or traffic impairment features are present.
- The codebase is archived as of late 2025; active development has moved to a successor project.
- RF simulation approximates channel behavior but cannot replicate real radio propagation, interference, or mobility effects.

## Constraints / What it can't do
- Requires Linux kernel 5.4+ and libsctp for SCTP transport
- ZMQ simulation requires libzmq; SDR hardware mode requires UHD driver
- DPDK support is optional but required for high-bandwidth low-latency deployments
- Split-8 configurations require UHD or ZMQ fronthaul driver; Split-7.2 does not
- Mandatory build dependencies: libfftw, libsctp, yaml-cpp, mbedTLS
- Repository is archived as of December 2025; active development moved to OCUDU
- Requires a compatible 5G core network (e.g., Open5GS) — does not include a 5GC
