# OpenKilda

**Repo:** https://github.com/telstra/open-kilda    **License:** Apache-2.0    **Language:** Java

## TL;DR
An open-source OpenFlow controller designed for global networks with high control-plane latency. Built by Telstra, handles up to 10,000 switches with 16 million flows. Based on Floodlight with Kafka and Storm.

## What it provides
flow-mirroring, storm-topology-processing, openflow-controller, web-dashboard, config-mutation, path-pinning, multi-switch-orchestration, sdn-flow-management, l2-network-services, blue-green-deployment, southbound-openflow, northbound-rest-api, kafka-event-streaming

## What it needs
docker-compose, zookeeper, kafka, orientdb, apache-storm, openflow-capable-switches

## Protocols
OpenFlow (primary switch control protocol)

## Capability
OpenKilda is a web-scale Software-Defined Networking (SDN) controller built by Telstra, designed to manage tens of thousands of OpenFlow switches simultaneously and control millions of flows. It uses a distributed processing architecture built on Apache Kafka and Apache Storm, with a graph database for topology and flow state persistence.

## Switch and Flow Control
- Manages OpenFlow switches using dual Floodlight controller instances
- Programs flow rules across the network via the OpenFlow protocol
- Maintains flow-level statistics collection across all managed devices

## Topology and Path Computation
- Stores network topology and flow state in a graph database
- Computes routes using a dedicated Path Computation Engine with configurable cost functions
- Supports flow groups for backup route diversity across multiple paths
- Recalculates paths automatically in response to hardware change events

## Configuration Management
- Applies service configuration using template-based management with YAML variable files
- Operates in multi-table pipeline mode by default
- Supports blue-green deployment configuration for zero-downtime controller upgrades
- Enables remote debug configuration via JDWP

## Monitoring and Telemetry
- Collects sub-second network metrics and visualizes them through a built-in reporting component
- Supports traffic mirroring and data gathering for flow-level analysis
- Provides a REST API and web GUI for programmatic and manual network management

## Fault Injection and Testing
- Creates virtual topologies in test mode to simulate switch and link failures
- Validates failover behavior using flow groups with pre-configured backup routes

## Constraints
- Requires Linux kernel 4.18 or later for Open vSwitch meters support
- Requires Open vSwitch 2.9 or later
- Single-table switch mode is deprecated since release 1.126.2; new features are available in multi-table mode only
- Scale is validated up to tens of thousands of switches; behavior beyond that boundary is not documented

## Constraints / What it can't do
- Linux kernel 4.18+ required for Open vSwitch (OVS) meters support
- Open vSwitch 2.9+ required
- Single-table switch mode is deprecated since release 1.126.2; new features are multi-table mode only
- Build requires Gradle 7.0+, Maven 3.3.9+, JDK 8+, Python 3.8+, Docker 19.03.3+, GNU Make 4.1+
- Supports up to tens of thousands of switches — not validated beyond that scale boundary
