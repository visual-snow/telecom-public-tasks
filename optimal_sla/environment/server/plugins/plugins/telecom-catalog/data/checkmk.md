# Checkmk

**Repo:** https://github.com/checkmk/checkmk    **License:** GPL-2.0    **Language:** Python

## TL;DR
Best-in-class infrastructure and application monitoring with 2000+ built-in integrations, SNMP support, and auto-discovery.

## What it provides
snmpv3-support, snmp-monitoring, ipmi-monitoring, web-dashboard, event-management, network-device-monitoring, streaming-telemetry, infrastructure-monitoring, rest-api, alerting-engine, auto-discovery

## What it needs
linux-host, docker-runtime, persistent-storage

## Protocols
SNMP (v1/v2c/v3), IPMI, HTTP/HTTPS (GUI, REST API, active checks), TCP (Checkmk agent protocol, port 6556), Livestatus (Unix socket and optional TCP port 6557), OpenTelemetry (application metrics, Cloud edition), Syslog (event console ingestion), SMTP (alert notifications via postfix)

## Capability
Checkmk is an IT monitoring system for infrastructure and application observability across physical, virtual, containerized, and cloud environments. It supports both agent-based and agentless monitoring with over 2000 integrations and auto-discovery. The system provides a web-based UI alongside a REST API and can be deployed in several editions ranging from open-source to multi-tenant managed service.

## Monitoring Coverage

- Host and service state tracking (OK/WARN/CRIT/UNKNOWN) with associated performance data
- Metric time series stored in RRD files with ML-based predictive threshold computation
- Hardware inventory collection for CPU, memory, disk, and network interfaces
- Database metrics for MySQL, PostgreSQL, Oracle, DB2, MongoDB, and SAP HANA
- Container and Kubernetes workload metrics
- Network device metrics via SNMP (v1/v2c/v3)
- Log file monitoring and file integrity/stat monitoring

## Data Collection Methods

- Agent-based TCP pull from monitored hosts
- Push agent mode (Cloud edition — agent initiates connection)
- Agentless SNMP polling
- IPMI for hardware telemetry
- Special agents for vendor APIs (AWS, Azure, GCP, VMware, and others)
- Piggyback relay for hosts that cannot be reached directly
- Active checks for ping, HTTP, TCP, DNS, and certificate validation
- Syslog and SNMP trap ingestion via the event console

## Notification and Alerting

- Notification engine with configurable rule-based routing
- Alert delivery via SMTP using a configurable mail relay host
- Event console for syslog and SNMP trap processing

## Editions

- Raw: open-source, community plugins, single-site
- Enterprise: distributed monitoring, LDAP, automated agent management
- Cloud self-hosted: Kubernetes and major cloud provider integration, OpenTelemetry, push agents
- MSP: multitenancy with isolated customer environments

## Constraints

- Distributed monitoring and LDAP integration require Enterprise edition or higher; Raw edition is single-site only
- OpenTelemetry application metrics ingestion and push agent auto-registration require Cloud edition
- Livestatus TCP access is disabled by default and must be explicitly enabled at startup
- Site name is fixed at creation time and cannot be changed without re-creating the site
- Site data must be persisted to survive restarts; re-creation without a persistent volume resets all configuration
- No native Prometheus scrape endpoint in Raw edition

## Constraints / What it can't do
- Docker image requires a pre-downloaded .deb package; it cannot pull from the internet during RUN — package must be COPY-ed in before build
- Only one OMD site per container is the expected pattern; the site name is fixed at container create time via CMK_SITE_ID
- Livestatus TCP (port 6557) is disabled by default and must be explicitly enabled via CMK_LIVESTATUS_TCP=on
- The build image (IMAGE_CMK_BASE) is not publicly distributed; building from source requires Checkmk's internal build infrastructure
- Distributed monitoring and LDAP integration require Enterprise edition or higher — Raw edition is single-site only
- OpenTelemetry application metrics ingestion requires Cloud edition
- Push agents and auto-registration of hosts require Cloud edition
- OMD site data volume must be mounted to persist configuration across container restarts; re-creation without volume resets all config
