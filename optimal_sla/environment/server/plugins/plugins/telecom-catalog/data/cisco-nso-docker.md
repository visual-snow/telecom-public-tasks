# Cisco NSO Docker

**Repo:** https://github.com/nso-developer/nso-docker    **License:** Apache-2.0    **Language:** Makefile/Shell

## TL;DR
Cisco Network Services Orchestrator in Docker — ecosystem for seamless NSO development, testing, and CI. Includes netsim for simulating network devices.

## What it provides
netconf-server, cli-management, netsim-device-simulation, config-mutation, dev-prod-docker-images, yang-datastore, ci-cd-pipeline, ssh-server, network-orchestration, multi-vendor-ned-support, restconf-server

## What it needs
cisco-nso-installer, cisco-ned-packages, linux-host, docker-daemon

## Protocols
CLI (NSO NCS CLI, J-style and C-style via runcmdJ / runcmdC make targets), NETCONF (port 830, used for device sync-from and configuration push), RESTCONF (port 443/80, exposed on base image), SSH (port 22, used for device management and netsim host-key fetching), YANG (data-model language for NEDs and service packages)

## Capability
The Cisco NSO Docker (NID) sandbox provides a fully functional Cisco Network Services Orchestrator environment running inside containers, built from an official NSO installer. It supports NED and service package development, testing, and validation through a Makefile-driven workflow with ephemeral test environments. The environment includes a production runtime image and a development image with a complete Python and Java toolchain.

## Orchestration and Workflow

- Build targets create and tear down multi-container test environments per run
- CI mode tags images by NSO version and pipeline ID; master branch receives a bare version tag
- Project skeletons (NED, package, and system repository templates) are available to bootstrap new work
- Incremental package compilation runs inside a live container via helper scripts

## Device Simulation

- Network devices are simulated using netsim containers, each modeling YANG-defined device types via ConfD
- Simulated devices can be stopped and restarted independently from NSO to replicate device unreachability
- NSO syncs from simulated devices over NETCONF; configuration is pushed the same way as with real devices

## Management Interfaces

- NSO is accessible via its CLI in both J-style and C-style modes
- NETCONF is available for device synchronization and configuration push
- RESTCONF is exposed for programmatic access
- SSH is used for device management and netsim host-key retrieval

## Observability and Debugging

- A health check polls NSO phase status at regular intervals to confirm the daemon is fully started
- Package operational status is verified by inspecting package status through the CLI
- Python remote debugging is available via debugpy on a runtime-assigned host port
- A live NSO restart can be triggered without container recreation by sending SIGHUP to the run process

## Fault Injection

- Individual netsim containers can be stopped to simulate device loss while NSO continues running
- Packages can be force-reloaded via CLI command or a build-time variable during a clean rebuild

## Constraints

- The NSO installer binary must be obtained directly from Cisco and supplied before any image can be built; pre-built images are not redistributable due to licensing
- Stopping a netsim container with SIGINT kills the ConfD VM immediately without flushing its configuration database; always stop netsim cleanly to preserve state
- The health check start period may be insufficient for environments with a large number of packages, requiring an explicit increase
- IPv6 network prefixes are randomized on each test environment start; tests that depend on a fixed IPv6 address must set the prefix explicitly via a build variable

## Constraints / What it can't do
- NSO installer binary (.bin file) must be obtained manually from Cisco and placed in nso-install-files/ — prebuilt images cannot be redistributed due to Cisco licensing
- Running docker commands typically requires root or docker group membership on the build host
- IMPORTANT: ncs_cmd healthcheck requires NSO to be fully started (phase != 0); start-period 60 s may be insufficient for large package sets
- Two teammates editing the same ncs.conf or CDB simultaneously will cause conflicts — each container owns its own CDB volume
- netsim is based on confd (BEAM VM) and must be stopped cleanly via stop.sh to flush CDB; SIGINT kills BEAM immediately without flushing
- IPv6 random ULA prefix is regenerated on each 'make start'; tests relying on a fixed IPv6 address must set IPV6_NET explicitly
