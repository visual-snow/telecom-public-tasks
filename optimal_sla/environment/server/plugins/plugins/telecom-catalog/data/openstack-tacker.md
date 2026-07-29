# OpenStack Tacker

**Repo:** https://github.com/openstack/tacker    **License:** Apache-2.0    **Language:** Python

## TL;DR
An OpenStack-based NFV Orchestrator service with built-in VNF Manager. Deploys and operates VNFs and CNFs on OpenStack and Kubernetes following ETSI MANO architecture.

## What it provides
nfv-orchestration, vnf-manager, cnf-lifecycle-management, etsi-mano-nfvo, tosca-template-processing, vim-management, vnf-deployment, nsd-management, rest-api-server

## What it needs
openstack-cluster, k8s-cluster, mysql-database, rabbitmq, keystone-auth, kolla-ansible

## Protocols
ETSI MANO NFV Orchestration API, OpenStack REST APIs (Keystone, Nova, Neutron, Heat)

## Capability
OpenStack Tacker is an NFV Orchestrator service that follows the ETSI MANO Architectural Framework for deploying and operating Virtual Network Functions. It provides end-to-end lifecycle management for VNFs running on OpenStack or Kubernetes infrastructure. The service exposes a REST API aligned with ETSI MANO NFV Orchestration standards and integrates with core OpenStack services for compute, networking, and orchestration.

## Orchestration
- Deploy, update, and terminate VNFs through the NFV Orchestration API
- Manage VNF lifecycle states including instantiation, scaling, healing, and termination
- Coordinate with OpenStack Heat for stack-based resource provisioning

## Infrastructure Targets
- Use OpenStack as a VIM for VNF workload placement
- Use Kubernetes as an alternative VIM for containerized VNF deployments
- Query and register VIM credentials for multi-site orchestration

## Management Interfaces
- Issue commands through the CLI client for all orchestration operations
- Interact with the Horizon web UI plugin for browser-based VNF management
- Authenticate and authorize all API calls via Keystone integration

## Deployment Modes
- Run in all-in-one mode with a full Devstack stack on a single machine
- Run in standalone mode with only the mandatory OpenStack services, suitable for CI environments

## Constraints
- Requires a minimum of 4 CPU cores, 16 GB RAM, and 80 GB storage
- Supported only on Ubuntu LTS; only the two most recent Ubuntu LTS releases are supported by Devstack
- Kubernetes VIM support is limited to Ubuntu host environments
- No built-in metrics collection or fault injection — external OpenStack telemetry services are needed for observability

## Constraints / What it can't do
- Minimum hardware: 4 CPU cores, 16 GB RAM, 80 GB storage
- Ubuntu LTS only; DevStack supports only the two latest Ubuntu LTS releases
- Kubernetes VIM support limited to Ubuntu hosts only
