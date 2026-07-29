# ONOS (Open Network Operating System)

**Repo:** https://github.com/opennetworkinglab/onos    **License:** Apache-2.0    **Language:** Java

## TL;DR
The only SDN controller platform that supports the transition from legacy 'brown field' networks to SDN 'green field' networks. Supports OpenFlow, P4Runtime, gNMI, and NETCONF southbound protocols with high availability clustering.

## What it provides
high-availability-clustering, netconf-client, openflow-controller, network-intent-abstraction, web-dashboard, config-mutation, sdn-controller, p4runtime-controller, ovsdb-client, restconf-client, gnmi-client, flow-rule-programming, rest-api, topology-discovery, network-virtualization

## What it needs
java-11+, mininet-or-openflow-switch, karaf-runtime, p4-capable-dataplane

## Protocols
OpenFlow, P4Runtime, gNMI, NETCONF, RESTCONF, OVSDB, BGP (via SDN-IP application)

## Capability
ONOS (Open Network Operating System) is an open-source SDN controller platform designed to manage both legacy brown-field and modern green-field networks from a single control plane. It provides high availability through clustering, distributed state management, and a pluggable southbound architecture that supports a wide range of network device protocols.

## SDN Control and Flow Management
- Supports proactive flow setup with pre-programmed forwarding rules
- Supports reactive flow setup with on-demand rule installation triggered by packet-in events
- Exposes a northbound intent framework with a global network view, network graph, and application-level intents

## Protocol Support
- OpenFlow, P4Runtime, gNMI, NETCONF, RESTCONF, OVSDB southbound drivers
- BGP interworking with legacy IP networks via the SDN-IP application
- IP-Optical use case modules for multi-layer network control

## Scalability and High Availability
- Clustered multi-node mode with device control sharding for horizontal scalability
- Standalone single-node mode for development and testing
- Distributed state management engine for consistent cluster-wide network view

## Configuration and Management
- Network configuration pushed via REST API using a JSON-based network config subsystem
- CLI available for runtime configuration, debugging, and operational queries
- Graphical UI with multi-layer topology viewing

## Observability
- REST API can be polled for current topology state and installed flow rules
- gNMI southbound support enables device-level telemetry subscriptions
- No built-in streaming telemetry aggregation pipeline

## Constraints
- Southbound protocol support is driver-dependent — not all protocols are available for all device types
- No built-in fault injection or chaos testing framework; cluster failure scenarios require manual network partitioning
- High-availability clustering requires manual cluster formation and explicit node address configuration
- No built-in network traffic measurement or telemetry aggregation pipeline

## Constraints / What it can't do
- Requires Bazel minimum version 1.0.0 and Python 3 for building from source
- High-availability clustering requires manual cluster formation and node address configuration
- No documented built-in fault injection or chaos testing support
- Southbound protocol support is driver-dependent — not all protocols available for all device types
