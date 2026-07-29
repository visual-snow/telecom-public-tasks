# LibreNMS Docker

**Repo:** https://github.com/librenms/docker    **License:** GPL-3.0    **Language:** Shell

## TL;DR
Docker image for LibreNMS, an auto-discovering PHP/MySQL/SNMP network monitoring system supporting Cisco, Juniper, HP, and 100+ vendors.

## What it provides
network-auto-discovery, snmpv3-support, snmp-trap-receiver, snmp-monitoring, bgp-monitoring, cdp-lldp-discovery, web-dashboard, multi-vendor-device-support, network-topology-mapping, syslog-collection, streaming-telemetry, ospf-monitoring, alerting-engine

## What it needs
mysql-or-mariadb, redis, smtp-relay, snmp-capable-devices-or-simulators

## Protocols
SNMP v2c, SNMPv3 (with authentication and privacy options), SNMP Traps, Syslog (TCP and UDP), CDP, LLDP, OSPF, BGP

## Capability
# Sandbox Capabilities

The sandbox is a containerized LibreNMS deployment — an auto-discovering network monitoring system backed by a relational database, a cache layer, and an SMTP relay. It supports a broad range of network vendors and device types via SNMP and syslog. It does not include packet capture, flow-based telemetry, streaming telemetry, or an external visualization layer.

## Discovery and Topology

- Automatic device discovery using neighbor protocols (CDP, LLDP)
- Network topology mapping derived from link-layer adjacency data
- BGP and OSPF neighbor visibility via SNMP

## Measurement

- Device availability and reachability status
- Interface traffic throughput, error counts, and drop rates
- CPU and memory utilization per device
- SNMP-polled metrics across supported vendor device types
- Inbound syslog events (TCP and UDP)
- Inbound SNMP trap events

## Alerting and Notification

- Alert rules configurable against any collected metric or event
- Email notification delivery via an integrated SMTP relay

## Deployment Modes

- Standalone mode: single instance handles both the web interface and polling
- Multi-dispatcher mode: polling workers scaled horizontally, coordinated through a shared cache
- Sidecar mode: syslog collection and trap reception run as isolated workers alongside the main instance

## Constraints

- Each librenms container requires NET_ADMIN and NET_RAW Linux capabilities — the application will not function without them.
- Volume ownership must be explicitly configured (PUID/PGID) — incorrect ownership prevents the application from starting.
- Multi-dispatcher mode requires a running cache service; without it, dispatcher sidecars cannot coordinate.
- All sidecar containers (dispatcher, syslog, trap receiver) must share the same data volume as the main container.
- No NetFlow, sFlow, or IPFIX collection — flow-based traffic analysis is not available.
- No streaming telemetry support (gNMI/gRPC) — all device data relies on SNMP polling or syslog push.
- No agent-based monitoring — devices must support SNMP or syslog to be observable.
- No built-in device configuration backup facility — no TFTP or FTP server is included.

## Constraints / What it can't do
- At least one dispatcher sidecar is required for polling to run in multi-dispatcher mode
- Redis is mandatory for multi-dispatcher deployments (dispatcher coordination)
- MariaDB 10 is the documented database; MySQL compatibility implied but not the primary target
- Volume ownership must be correctly set (PUID/PGID) or the application fails to start
- NET_ADMIN and NET_RAW Linux capabilities are required on each librenms container
- All sidecar containers (dispatcher, syslogng, snmptrapd) share the same /data volume as the main container
