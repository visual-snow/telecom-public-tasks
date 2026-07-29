# OpenConfig gNMI Gateway

**Repo:** https://github.com/openconfig/gnmi-gateway    **License:** Apache-2.0    **Language:** Go

## TL;DR
Modular, distributed, and highly available service for connecting to multiple gNMI targets for network telemetry. Supports clustering via Zookeeper with Prometheus and Kafka exporters.

## What it provides
gnmi-gateway, gnmi-aggregator, telemetry-collection, prometheus-exporter, kafka-exporter, openconfig-streaming, grpc-telemetry-proxy, high-availability-clustering

## What it needs
zookeeper-cluster, gnmi-targets, prometheus-server, kafka-broker

## Protocols
gNMI Subscribe RPC, OpenConfig data models, gRPC, TLS

## Capability
gNMI Gateway is a distributed, highly available service for connecting to multiple gNMI targets and proxying streaming telemetry subscriptions to downstream consumers. It decouples consumers from direct target connections through a local cache, and supports pluggable target loaders and exporters. The service can run as a single instance or in a coordinated cluster.

## Target Loaders
- JSON file-based loader for static target definitions
- Netbox integration for dynamic target discovery
- Simple file-based loader for lightweight setups

## Exporters
- Debug exporter that logs raw notifications to standard output
- Kafka exporter for real-time gNMI notification streaming
- Prometheus exporter that extracts metric values from OpenConfig paths

## Protocols and Data Models
- gNMI Subscribe RPC over gRPC
- OpenConfig data models for structured telemetry paths
- TLS for all target connections

## Cluster Coordination
- Standalone mode requires no external coordinator
- Clustered mode uses Apache Zookeeper for instance coordination and target locking
- Per-target flags control TLS verification behavior and cluster lock participation

## Constraints
- Pre-release and experimental status — API and behavior may change without notice
- Only the gNMI Subscribe RPC is supported; Get and Set operations are not implemented
- TLS is mandatory per the gNMI specification; plaintext connections are not supported
- Zookeeper timing constraints make geographically distributed deployments impractical
- No built-in time-series storage; metric persistence requires an external Prometheus or Kafka deployment

## Constraints / What it can't do
- Pre-release/experimental status — API and behavior may change
- Only gNMI Subscribe RPC is supported; Get and Set operations are not implemented
- Requires Golang 1.14+
- TLS is mandatory per gNMI spec; plaintext connections are not supported
- Zookeeper tickTime limits make cross-region distributed deployments impractical
