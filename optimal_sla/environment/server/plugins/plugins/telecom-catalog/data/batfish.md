# Batfish

**Repo:** https://github.com/batfish/batfish    **License:** Apache-2.0    **Language:** Java

## TL;DR
Offline network configuration analysis tool that finds bugs and guarantees correctness of planned or current network configurations. Builds a vendor-neutral model from device configs and performs multi-dimensional analysis (reachability, routing, ACLs, BGP/OSPF sessions) without accessing live devices.

## What it provides
isis-analysis, acl-verification, rip-analysis, eigrp-analysis, route-analysis, multi-vendor-config-parsing, rest-api, ospf-analysis, offline-config-analysis, network-config-analysis, protocol-analysis, change-impact-analysis, compliance-checking, jupyter-notebook-interface, reachability-analysis, pre-deployment-validation, bgp-analysis, firewall-policy-analysis

## What it needs
docker-runtime, 8gb-ram-minimum, python-pybatfish-client, network-config-files

## Protocols
BGP, OSPF, IS-IS, EIGRP, RIP, ACLs, Firewall policies, IPsec/VPN (config parsing), iptables

## Capability
# Sandbox Capabilities

Batfish is an offline network configuration analysis tool that builds a vendor-neutral model from device configuration files and performs correctness verification without accessing live devices. It supports routing protocols, ACLs, firewall policies, and compliance checks across multi-vendor topologies. It does not monitor live traffic, connect to real devices, or simulate a live data plane.

## Routing Analysis
- BGP session establishment validity and route advertisement correctness.
- OSPF, IS-IS, EIGRP, and RIP neighbor and propagation correctness.
- Route behavior under single-link or single-device failure scenarios.

## Access Control and Policy
- ACL permit/deny outcome verification for arbitrary source/destination pairs.
- Firewall policy traversal analysis.
- IPsec/VPN and iptables policy parsing and correctness checking.

## Reachability
- Host-to-host and subnet-to-subnet reachability across the modeled topology.
- Service availability analysis under failure conditions.

## Compliance and Drift
- Configuration compliance checking against operator-defined standards (AAA, NTP, logging, SSH, MTU).
- Detection of undefined or unreferenced configuration structures.
- Functional equivalence comparison between two configuration snapshots for change impact analysis.

## Analysis Modes
- Pre-deployment validation against candidate configurations before any push.
- Post-deployment analysis of current production configurations.
- Differential analysis comparing two snapshots to assess change impact.
- Compliance auditing against policy rules.

## Constraints
- Input is always static configuration files — live traffic, packet captures, and real-time telemetry are not supported.
- Analysis is point-in-time only; no continuous monitoring or streaming updates.
- Vendor support for Aruba, Dell Force10, and Foundry is partial — configuration parsing may be incomplete.
- No built-in graphical interface; all queries require Python or the REST API.

## Constraints / What it can't do
- Requires device configuration files as input — cannot analyze live traffic or packet captures
- Minimum 8 GB RAM required; production workloads recommend 32 GB RAM
- No real-time or streaming telemetry — analysis is always point-in-time snapshot-based
- Limited vendor support for Aruba, Dell Force10, and Foundry (partial parsing only)
- Pybatfish client must be installed separately — not bundled in base Docker image
- No built-in GUI beyond Jupyter notebooks; all automation requires Python or REST API
