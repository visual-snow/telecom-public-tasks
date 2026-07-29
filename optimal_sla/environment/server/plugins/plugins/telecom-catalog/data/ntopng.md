# ntopng

**Repo:** https://github.com/ntop/ntopng    **License:** GPL-3.0    **Language:** C++

## TL;DR
Web-based traffic and security network traffic monitoring with deep packet inspection (nDPI), flow analysis, and real-time alerting.

## What it provides
traffic-visualization, flow-analysis, snmp-monitoring, ipfix-collection, web-dashboard, security-monitoring, real-time-alerting, ndpi-classification, packet-capture, netflow-collection, deep-packet-inspection, sflow-collection, protocol-analysis

## What it needs
redis, clickhouse, nprobe, linux-host, network-interface-access

## Protocols
NetFlow v5, NetFlow v9, IPFIX, sFlow, SNMP, nDPI / Deep Packet Inspection (application-layer protocol detection), eBPF (kernel-level packet capture on Linux)

## Capability
ntopng is a web-based network traffic monitoring application that performs deep packet inspection using the nDPI library. It supports real-time flow analysis, alerting, and host behavioral analysis, and can ingest traffic either by capturing live packets from a network interface or by receiving flow telemetry from external probes. The system stores state and flow records in Redis and exposes its interface through a web UI backed by a Lua scripting layer.

## Packet and Flow Capture

- Captures live traffic from a network interface using libpcap or eBPF kernel-level capture
- Operates as a flow collector, receiving NetFlow v5, NetFlow v9, IPFIX, and sFlow from upstream probes
- Classifies traffic at the application layer via nDPI deep packet inspection
- Supports SNMP for device and interface discovery

## Traffic Measurement

- Records per-flow statistics: bytes, packets, and duration in real time
- Produces top-talker rankings and application-layer protocol breakdowns
- Stores historical flow data with a configurable retention window
- Generates interface-level and aggregate throughput graphs over time

## Alerting and Behavioral Analysis

- Fires alerts on threshold breaches, traffic anomalies, and security events
- Scores host reputation and tracks behavioral patterns across flows
- Alert thresholds and behavioral checks are defined in editable Lua scripts

## Configuration

- Input source (live interface or flow probe) selected at startup
- Redis connection endpoint, HTTP/HTTPS listening port, and data retention period are all configurable
- Community edition is free under GPLv3; enterprise features require a license key

## Constraints

- A running Redis instance is required; ntopng will not start without one
- Enterprise features such as extended retention and advanced analytics are unavailable in the community build
- Standard libpcap becomes a bottleneck at multi-Gbps capture rates; high-throughput environments require PF_RING or eBPF
- No built-in traffic replay or fault injection mechanism is available

## Constraints / What it can't do
- Requires a running Redis instance — ntopng will not start without it
- No built-in docker-compose file found in main/dev branches; deployment must be scripted manually or via third-party images
- Enterprise features (e.g., extended retention, advanced analytics) are not available under the GPLv3 community build
- High-throughput environments require PF_RING or eBPF; standard libpcap becomes a bottleneck at multi-Gbps rates
