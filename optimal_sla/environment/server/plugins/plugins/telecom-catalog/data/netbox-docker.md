# NetBox Docker

**Repo:** https://github.com/netbox-community/netbox-docker    **License:** Apache-2.0    **Language:** Python

## TL;DR
Docker image of NetBox, the premier network source of truth powering network automation with IPAM and DCIM.

## What it provides
ipam-management, dcim-inventory, network-source-of-truth, rest-api-server, graphql-api, web-dashboard, ip-prefix-management, vlan-management, rack-management, device-inventory, cable-management, circuit-tracking, virtualization-inventory

## What it needs
postgresql, redis, docker-compose

## Protocols
HTTP REST API — full CRUD over /api/ endpoints for all NetBox objects, GraphQL — available at /graphql/ for flexible query-based data retrieval, HTTP — web UI served on container port 8080 (no TLS termination in compose; handled externally)

## Capability
# NetBox Docker — Sandbox Capabilities

NetBox Docker is a community-maintained compose packaging of NetBox, a network source-of-truth application covering IP address management (IPAM) and data-center infrastructure management (DCIM). The stack runs the NetBox web application, a background task worker, a relational database, and two separate cache instances. It does not include TLS termination, metrics export, log aggregation, or pre-loaded seed data.

## Data Modeling and IPAM/DCIM

- Create, read, update, and delete IP prefixes, addresses, VLANs, VRFs, and ASNs
- Model physical and virtual infrastructure: sites, racks, devices, device roles, interfaces, cables, and power feeds
- Manage virtual machines, clusters, and virtual interfaces alongside physical assets
- Organize resources with tenants, tags, and custom fields

## API Access

- Full REST API with CRUD operations across all object types
- GraphQL endpoint available for flexible, query-based data retrieval
- Web UI accessible over HTTP for interactive management
- Automated admin account provisioned on first run via environment variables

## Background Jobs

- Asynchronous job processing for webhooks, custom scripts, and scheduled reports
- Worker liveness monitored independently from the main application

## Integration and Customization

- LDAP authentication available through environment-based configuration
- Override compose pattern allows local customization without modifying base files
- Configuration injected entirely through environment files — no in-container edits required

## Fault Simulation

- Database-unavailable scenario reproducible by stopping the database service; the application returns errors on all data operations
- Job-queue failures observable by stopping the cache/queue service while the worker is running
- Network partitions between services can be simulated by removing the shared internal network

## Constraints

- No port is exposed to the host in the default configuration; external access requires a reverse proxy or a compose override
- The image version tag must match the checked-out repository tag exactly; mismatches cause database migration errors
- No metrics endpoint or Prometheus exporter is included; application health is verified only through internal health checks
- Data is stored in named volumes and is not portable without explicit backup and restore procedures
- The housekeeping scheduler is not included in the default compose file and must be added manually

## Constraints / What it can't do
- Docker >= 20.10.10 and containerd >= 1.5.6 are required; older Docker versions are unsupported
- docker-compose >= 1.28.0 is required for the override-file merge behaviour to work correctly
- The container image version tag must match the Git repository tag checked out; mismatches cause migration errors
- No port is published to the host in the default compose file — a separate reverse proxy or override is required for external access
- The stack uses six named volumes; data is not portable without explicit volume backup/restore procedures
- Kubernetes deployments are documented separately and are not covered by the base compose configuration
