# NetXMS

**Repo:** https://github.com/netxms/netxms    **License:** GPL-2.0    **Language:** Java

## TL;DR
Open-source network and infrastructure monitoring and management solution providing unified monitoring from switches to applications.

## What it provides
network-topology-discovery, alerting-engine, snmpv3-support, snmp-monitoring, agent-based-monitoring, web-dashboard, ssh-management, streaming-telemetry, infrastructure-monitoring, unified-network-management, wmi-collection, icmp-polling

## What it needs
postgresql-or-mysql, java-runtime-17+, persistent-storage

## Protocols
SNMP v1/v2c/v3, ICMP, SSH, WMI, LLDP, CDP, STP, Syslog (receive and forward), SNMP traps (receive and forward), REST API (HTTP/HTTPS), RADIUS, LDAP

## Capability
NetXMS is an open-source, enterprise-grade network and infrastructure monitoring system that provides performance and availability monitoring with event processing, alerting, reporting, and graphing across all layers of IT infrastructure. The sandbox runs a fully operational multi-service deployment backed by PostgreSQL, exposing the management server, a local monitoring agent, and a web-based console.

## Monitoring and Measurement

- Collects network and I/O performance metrics, CPU and memory consumption, and process-level metrics
- Reads hardware sensor data and monitors network service availability
- Analyzes log file content in real time and supports application-level custom metrics
- Tracks business service availability and SLA compliance
- Gathers routing table, ARP cache, VLAN, switch forwarding database, and wireless access point data

## Protocol Support

- Communicates via SNMP v1/v2c/v3, ICMP, SSH, WMI, LLDP, CDP, STP, and RADIUS
- Receives and forwards syslog messages and SNMP traps
- Exposes a REST API over HTTP/HTTPS and supports LDAP for directory integration

## Deployment Modes

- Single-server mode with all components on one host
- Distributed zone-based mode using proxy agents per network zone, supporting overlapping subnets
- High-availability mode with multiple proxy agents per zone, automatic failover, and load balancing
- Agent inbound mode (server connects to agent) and agent outbound mode (agent connects to server, firewall-friendly)

## Scripting and Automation

- Built-in scripting language (NXSL) runs inside an isolated VM on the management server
- NxShell provides a Python/Java scripting interface for external automation
- Database management operations (integrity check, schema upgrade, lock release) are available as one-shot commands

## Constraints

- The version environment variable must be set before any service starts; containers will not launch without it
- The management agent address must point to a running agent instance for web service checks and SSH proxy queries to function
- The database service must pass a health check before the server or initialization containers are allowed to start
- Schema upgrade via the background-upgrade profile must be invoked manually and is excluded from the default startup sequence
- NXSL scripts run in isolated VMs with controlled access and cannot reach the host filesystem directly
- No built-in packet capture, NetFlow, or sFlow analysis is available in this environment
- No native Kubernetes or container orchestration monitoring is provided out of the box

## Constraints / What it can't do
- Docker images are linux/amd64 only; ARM builds are not yet available as official Debian packages for ARM are not released
- NETXMS_VERSION environment variable is required — containers will not start without it (compose enforces :?)
- ManagementAgentAddress must point to a running agent instance for web services and SSH checks to function
- Database must be healthy (pg_isready) before server or init containers start (compose depends_on healthcheck)
- background-upgrade profile is excluded from docker compose up and must be invoked manually
- NXSL scripts run in isolated VMs with controlled access — no arbitrary host filesystem access from scripts
- Web console default port is 8443 (HTTPS); HTTP port 8080 is available in the image but not exposed in the provided compose
