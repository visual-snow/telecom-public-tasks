# Observium Docker

**Repo:** https://github.com/trick77/docker-observium    **License:** unknown    **Language:** Shell

## TL;DR
Containerized Observium Community Edition with auto-provisioned MariaDB, Apache, Smokeping integration, and SNMP device auto-discovery.

## What it provides
smokeping-integration, network-auto-discovery, snmp-monitoring, web-dashboard, network-health-visualization, lldp-cdp-topology, multi-service-compose-stack, device-polling, streaming-telemetry, mariadb-backend

## What it needs
snmp-enabled-devices, network-access-to-targets, docker-engine, docker-compose

## Protocols
SNMP v2c (default device polling via snmp-devices.txt import), SNMP v3 (supported by Observium for device discovery and polling), WMI (Windows Management Instrumentation for Windows hosts), CDP (Cisco Discovery Protocol for topology mapping), LLDP (Link Layer Discovery Protocol for topology mapping), ICMP (Smokeping latency probing), HTTP/HTTPS (web UI on port 8080 internally)

## Capability
Observium Community Edition is a network monitoring platform that polls devices via SNMP, tracks latency, and presents collected data through a web interface. The environment pairs the monitoring application with a relational database backend, a latency prober, and a container-based job scheduler. All configuration is driven by environment variables, which are automatically translated into application configuration at startup.

## Device Monitoring
- Poll managed devices every 5 minutes using SNMP v2c or v3
- Run device discovery every 5 minutes for newly added devices; full rediscovery every 6 hours
- Import devices in bulk at startup from a plain-text file specifying hostname, community, version, transport, and description
- Add or manage individual devices post-startup through the web interface

## Latency Monitoring
- Probe registered targets with ICMP at regular intervals using the integrated latency monitoring service
- Store round-trip-time history in RRD format for long-term trend visualization
- Regenerate target configuration automatically every 5 minutes from the current device list

## Topology and Protocol Support
- Discover network topology using CDP and LLDP neighbor data reported by devices
- Support Windows host monitoring via WMI in addition to SNMP
- Collect all performance metrics as RRD time-series data, retained in a dedicated storage volume

## Data Retention and Backup
- Retain daily backups of both the database and RRD data for the last 10 cycles; older backups are removed automatically
- Store RRD graph data and Smokeping latency data in separate persistent volumes

## Configuration and Debug
- Translate environment variables with a reserved prefix into nested application config at container startup, supporting nested keys, dash substitution, and indexed arrays
- Enable verbose startup logging to inspect the generated configuration (note: this exposes credential values in logs)
- Toggle debug logging independently without restarting the full stack

## Fault Injection
- Simulate database connection failure by setting an aggressive connection timeout or providing wrong credentials
- Trigger configuration generation failure by supplying malformed environment variable keys
- Exercise distributed initialization locking by running multiple application replicas simultaneously

## Constraints
- First startup requires 2-3 minutes for database schema initialization before the web interface becomes available
- The latency monitor target configuration is overwritten every 5 minutes; manual edits to that file do not persist
- The job scheduler requires read-only access to the Docker socket and will not function without it
- Graceful database shutdown requires up to 45 seconds; terminating the process before that window may corrupt data
- No TLS termination is provided within the environment; a reverse proxy is required for HTTPS access
- Alerting and notifications are not built in; email alerts depend on external SMTP configuration
- Only Community Edition features are available; syslog ingestion, NetFlow, and billing modules are not included

## Constraints / What it can't do
- Docker Engine 20.10+ and Docker Compose 2.0+ required; does not support legacy docker-compose v1
- First startup takes 2-3 minutes for database schema initialization; subsequent starts are faster
- Ofelia scheduler requires access to Docker socket (/var/run/docker.sock) mounted read-only
- Smokeping Targets config is regenerated every 5 minutes by ofelia; manual edits to /etc/smokeping/config.d/Targets are overwritten
- Only the last 10 backups are retained (older ones deleted by trim-backup-* ofelia jobs)
- MariaDB stop_grace_period is 45 seconds; forceful shutdown before this may corrupt the database
- OBSERVIUM__ env var keys with leading-zero numeric values are kept as strings (e.g., '007') to prevent PHP integer coercion
