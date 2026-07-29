# Colosseum Near-RT RIC

**Repo:** https://github.com/wineslab/colosseum-near-rt-ric    **License:** Apache-2.0    **Language:** C

## TL;DR
Minimal near-RT RIC (O-RAN SC Bronze release) adapted for the Colosseum wireless network emulator with support for concurrent base station and xApp connections.

## What it provides
near-rt-ric, e2ap-interface, rmr-message-routing, e2term-endpoint, e2mgr-service, xapp-hosting, sctp-transport, o-ran-e2-simulation, containerized-ric-stack

## What it needs
docker-engine, sctp-support, linux-host, colosseum-emulator-optional

## Protocols
E2AP — E2 application protocol between RAN nodes and e2term, SCTP — Transport for E2 interface (e2term listens on port 36422), RMR — RIC Message Router for inter-container messaging (routes keyed by message type IDs), Redis (RESP) — In-memory state store between e2mgr and db on port 6379

## Capability
The Colosseum Near-Real-Time RIC is a minimal O-RAN Software Community RIC (Bronze release) adapted for the Colosseum wireless network emulator as part of the OpenRAN Gym project. It provides E2 termination, E2 management, routing, and an in-memory state store, supporting concurrent connections from multiple base stations and multiple xApps. It is designed to run inside Colosseum LXC containers and is orchestrated entirely through shell scripts.

## Interfaces and Protocols

- E2AP over SCTP connects RAN nodes to the E2 termination component
- RIC Message Router handles inter-component messaging, keyed by message type identifiers
- Redis serves as the in-memory state store between the E2 manager and the database component
- Two deployment modes are supported: standard mode with network address translation for Colosseum, and a co-located mode for Arena environments where RIC and DU share the same machine

## Observability

- RIC Indication Messages are received from RAN nodes at a 250 ms default periodicity
- E2 termination logs expose gNB connection events and message processing latency at nanosecond resolution in debug mode

## Configuration

- The network interface for SCTP binding is selected at startup and determines which physical or virtual interface the E2 termination listens on
- A static routing table maps message type identifiers to component addresses and must be regenerated manually whenever xApp assignments change
- The gNB identifier and xApp identifier are injected at runtime through environment variables
- E2 termination behavior, including log level and trace mode, is controlled through a mounted configuration file

## Constraints

- The environment is designed exclusively for Colosseum; the base container images are only available to Colosseum users and cannot be used outside that platform
- The static routing table must be manually rebuilt and all affected components restarted whenever xApp network assignments or message type mappings change
- Only a single xApp IP slot is pre-allocated by default; running multiple xApps requires modifying the network setup and regenerating the routing table
- This is a Bronze release baseline and does not include the A1 interface, O1 management interface, xApp onboarding workflow, or a distributed shared data layer

## Constraints / What it can't do
- Designed exclusively for Colosseum LXC container environment; base Docker images are only available to Colosseum users via the coloran-near-rt-ric-prebuilt container image
- No docker-compose file — containers are orchestrated exclusively through shell scripts (setup-ric.sh, setup-sample-xapp.sh); no Kubernetes or Helm support at this layer
- Static RMR routing table (router.txt) must be manually regenerated and containers restarted if xApp IP or message type assignments change
- Single xApp IP slot pre-allocated (10.0.2.24); running multiple xApps requires modifying setup-lib.sh and regenerating routing table
- Bronze release baseline — does not include A1 interface, O1 interface, or SDL (Shared Data Layer) federation present in later O-RAN SC releases
