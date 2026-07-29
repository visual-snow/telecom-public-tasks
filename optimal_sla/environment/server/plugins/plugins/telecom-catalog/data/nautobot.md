# Nautobot

**Repo:** https://github.com/nautobot/nautobot    **License:** Apache-2.0    **Language:** Python

## TL;DR
Network Source of Truth and Network Automation Platform built on Django. Fork/evolution of NetBox with enhanced automation capabilities, plugin system, GraphQL, and native Git integration.

## What it provides
rest-api-server, graphql-api, network-source-of-truth, ip-address-management, dcim-modeling, network-automation-platform, web-dashboard, plugin-system, git-integration, device-inventory, circuit-management, vlan-management, prefix-management

## What it needs
postgresql, redis

## Protocols
HTTP/REST API, GraphQL, WebSockets (via Django Channels), Webhooks (HTTP callbacks)

## Capability
# Sandbox Capabilities

Nautobot is a web-based network infrastructure management platform that serves as a Network Source of Truth — a centralized inventory and automation hub for network operations. It provides structured storage for devices, IP space, circuits, racks, and their relationships, exposed through REST and GraphQL APIs. The sandbox does not include any live network devices, telemetry collection, or configuration push capability.

## Inventory and Data Modeling

- Device inventory with site, rack, and role assignments
- IP address management covering prefixes, VLANs, and address utilization
- Circuit and provider tracking with status
- Custom fields and user-defined relationships between any data objects
- Data validation rules for naming standards and object constraints

## API and Integration

- REST API for full CRUD operations on all data models
- GraphQL API for flexible, relationship-aware queries
- Webhook system for outbound HTTP callbacks on data changes
- Git-based loading of YAML configuration contexts into data models

## Automation and Jobs

- Background job execution with scheduling support
- Job and task execution history for auditability
- Change log providing a full audit trail of data modifications
- Plugin system for extending models, APIs, and the UI

## Observability

- Audit trail of all create, update, and delete operations
- Job execution history and status tracking
- IP prefix and VLAN utilization reporting
- Rack utilization tracking

## Constraints

- No built-in device communication — the platform cannot push configuration or poll devices over SSH, SNMP, or any CLI protocol; automation against live devices requires external tools or plugins.
- No telemetry or time-series storage — there is no native mechanism for ingesting or storing streaming metrics or operational state.
- No built-in alerting engine — notifications depend entirely on webhooks delivered to external systems.
- Plugin installation requires an application restart and may require database migrations, making plugin changes a disruptive operation.
- Git integration is limited to loading YAML files as configuration contexts; arbitrary file types are not supported.

## Constraints / What it can't do
- Requires PostgreSQL as the relational database backend (MySQL supported but PostgreSQL is primary)
- Requires Redis for Celery task queue and caching — cannot run without it
- Plugin installation requires application restart and potential database migrations
- Git integration only loads YAML data files as config contexts — not arbitrary file types
- No built-in network device communication or configuration push — automation relies on external tools or plugins
- Multi-tenancy is not native; requires plugin-based extensions for full tenant isolation
