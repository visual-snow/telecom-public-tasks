# ktranslate (Kentik)

**Repo:** https://github.com/kentik/ktranslate    **License:** Apache-2.0    **Language:** Go

## TL;DR
Network data translation system supporting SNMP, flow protocols, and streaming telemetry with multi-format output (JSON, Prometheus, InfluxDB, NetFlow).

## What it provides
snmp-collection, netflow-ingestion, sflow-ingestion, ipfix-ingestion, gnmi-telemetry-collection, multi-format-export, prometheus-metrics-export, influxdb-export, flow-format-translation, network-telemetry-pipeline

## What it needs
snmp-target-devices, flow-exporter, gnmi-capable-device, prometheus-or-influxdb-backend

## Protocols
SNMP (v1/v2c/v3), NetFlow v5, NetFlow v9, IPFIX, sFlow, gNMI (streaming telemetry), Syslog (RFC3164, RFC5424, RFC6587), Prometheus scrape endpoint, HTTP (input and output sink), Kafka (output sink), AWS SQS (event trigger for S3 objects)

## Capability
ktranslate is a Kentik open-source network telemetry agent that collects SNMP metrics, flow records (NetFlow, IPFIX, sFlow), syslog messages, and streaming telemetry, then translates and forwards them to configurable observability sinks. It supports enrichment via GeoIP and DNS resolution, rollup aggregations, filtering, and sampling before export. Configuration is driven entirely by a YAML file and CLI flags with no web interface.

## SNMP Polling

- Polls network devices for interface counters and device metrics using SNMP v1, v2c, or v3
- Device inventory supplied via an external YAML file; discovery mode can auto-detect devices on a subnet
- Single-poll and walk modes allow targeted, one-shot queries against individual devices for testing or validation

## Flow Collection

- Receives NetFlow v5/v9, IPFIX, and sFlow records on a configurable UDP listener
- Captured fields include timing, bytes, packets, source and destination addresses and ports, protocol, interface indexes, VLAN tags, TCP flags, and autonomous system numbers
- Sampling rates are preserved and exported with each flow record

## Syslog Ingestion

- Accepts syslog messages over TCP, UDP, and Unix sockets
- Supports RFC3164, RFC5424, and RFC6587 framing variants

## Data Enrichment

- Resolves IP addresses to hostnames via a built-in DNS resolver
- Applies MaxMind GeoLite2 geographic data when a valid license key is available
- Supports custom tag maps and external enrichment webhooks for additional field decoration

## Output and Export

- Routes processed data to one or more sinks: Kafka, Prometheus, HTTP, file, S3, cloud storage, New Relic, or stdout
- Output serialization formats include JSON, flat JSON, Avro, Prometheus exposition, InfluxDB line protocol, Elasticsearch, and NetFlow
- Rollup aggregations (sum, topK) can be computed over configurable dimensions before forwarding
- Compression options include gzip, snappy, and deflate

## Operational Modes

- Flow-only mode disables SNMP polling for isolated flow pipeline testing
- AWS Lambda and VPC Flow log modes enable cloud-native ingestion
- A dry-run estimation flag records payload sizes for New Relic without transmitting data

## Constraints

- GeoIP enrichment requires a MaxMind license key provided at build time; without it geographic fields are unavailable
- No built-in fault injection, flow replay, pcap ingestion, or threshold-based alerting capabilities
- Rollup output and raw alpha flows cannot be routed to separate sinks independently without an explicit flag
- No native TLS termination for flow input; TLS applies only to HTTP serving endpoints
- SNMP device inventory must be maintained manually in an external file unless discovery mode is enabled

## Constraints / What it can't do
- Requires a MaxMind license key at Docker image build time for GeoIP enrichment; without it geo enrichment is unavailable
- SNMP device list must be supplied as an external YAML file; no built-in device auto-detection without enabling discovery mode
- docker-compose example is hardcoded for New Relic sink only; other sinks require manual command construction
- Flow listener binds to 0.0.0.0:9995 by default; host network mode required in Docker to receive external flow traffic
- Rollup export and alpha/raw flows cannot be sent to separate sinks independently without the -rollup_and_alpha flag
- No native TLS termination for flow input; SSL only applies to HTTP serving endpoints (-ssl_cert_file / -ssl_key_file)
