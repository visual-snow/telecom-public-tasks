# Nornir

**Repo:** https://github.com/nornir-automation/nornir    **License:** Apache-2.0    **Language:** 

## TL;DR
Pluggable multi-threaded Python automation framework with inventory management for operating collections of network devices. Used as the execution engine behind Nautobot Golden Config, SuzieQ, and many other tools.

## What it provides
network-automation-framework, multi-threaded-task-execution, inventory-management, netconf-client, restconf-client, ssh-cli-automation, gnmi-client, multi-vendor-device-access, config-templating, plugin-ecosystem

## What it needs
network-devices-or-emulator, nornir-plugins, containerlab-or-similar, python-3.8+, napalm-or-scrapli-or-netmiko

## Protocols
SSH/CLI (via nornir-netmiko, nornir-paramiko, nornir-scrapli), NETCONF (via nornir-scrapli or nornir-napalm), RESTCONF (via nornir-napalm or custom HTTP tasks), gNMI (via nornir-scrapli-gnmi or custom plugins), SNMP (via custom task plugins), HTTP/REST (via requests-based task plugins)

## Capability
Nornir is a pure-Python, pluggable automation framework for network devices that handles inventory management and concurrent task dispatching across many devices. It exposes no domain-specific language — all automation logic is expressed as ordinary Python functions. An extensible plugin architecture covers connections, runners, and inventory backends.

## Protocols

- SSH and CLI access via connection plugins based on Netmiko, Paramiko, or Scrapli
- NETCONF via Scrapli or NAPALM connection plugins
- RESTCONF via NAPALM or custom HTTP task functions
- gNMI via Scrapli-gNMI or custom plugins
- SNMP via custom task plugins
- HTTP/REST via requests-based task functions

## Inventory Management

- Hosts file defines per-device entries including hostname, platform, groups, and arbitrary data fields
- Groups file holds shared defaults for device families
- Defaults file provides global fallbacks across all hosts
- All inventory values are overridable at runtime through initialization arguments
- Dynamic inventory requires a custom plugin; static file-based inventory is the default

## Execution Modes

- Threaded runner executes tasks across all hosts in parallel with a configurable worker count
- Serial runner executes one host at a time, isolating per-device failures
- Dry-run support is protocol-dependent and delegated to the connection plugin

## Results and Observability

- Each task run returns a structured result object per host containing output, status, and exception details
- Failed-host tracking is available on the aggregated result after any run
- No built-in metrics or timing — instrumentation must be added inside task functions

## Constraints

- Python 3.10 or higher is required; older Python versions are not supported
- All connection and inventory plugins must be installed separately; none are bundled with the core framework since version 3.0.0
- Concurrency is thread-based and subject to the GIL — CPU-heavy tasks do not scale linearly with worker count
- Inventory is static at runtime by default; reflecting live changes requires a custom inventory plugin
- No built-in secret or credential vault integration; external wiring is required
- No built-in test or assertion framework; correctness checks must be written inside task functions

## Constraints / What it can't do
- Python 3.10 or higher is required; older Python versions are not supported
- No plugins are bundled since v3.0.0 — all connection/inventory plugins must be installed separately via pip
- No built-in CLI or REPL; automation logic must be expressed as Python scripts or notebooks
- No native Docker image or docker-compose provided in the core repository
- Concurrency model is thread-based (GIL-bound), not async/process-based — CPU-heavy tasks do not scale linearly
- Inventory data is static at runtime by default; dynamic inventory requires a custom plugin
