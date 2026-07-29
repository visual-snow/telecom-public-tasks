# Oxidized

**Repo:** https://github.com/ytti/oxidized    **License:** Apache-2.0    **Language:** Ruby

## TL;DR
Network device configuration backup tool and modern RANCID replacement. Connects to devices via SSH/Telnet, pulls configurations, and stores them in a Git repository with full version history and diff capabilities.

## What it provides
network-config-backup, git-version-control, multi-vendor-device-support, ssh-telnet-connectivity, config-diff-tracking, rest-api, web-dashboard, snmp-polling

## What it needs
network-devices-or-simulators, git-repository, ruby-runtime

## Protocols
SSH (with optional exec-channel disabling), Telnet, SNMP (implied via broad OS support), HTTP/HTTPS (source input and output destination)

## Capability
Oxidized is a network device configuration backup tool that automatically retrieves and versions configurations from over 130 network operating system types. It serves as a modern replacement for RANCID, combining Git-based version history, a REST API, and syslog-driven change detection. The hook system enables integration with external notification and automation targets.

## Configuration Retrieval

- Continuously polls devices on a configurable interval using a parallel threading engine
- Supports on-demand fetches and priority queuing for individual nodes via the REST API
- Connects to devices over SSH or Telnet depending on model handler requirements
- Reads the device inventory from sources including CSV files, SQLite, MySQL, or an HTTP endpoint

## Versioning and Change Tracking

- Stores retrieved configurations in a Git repository, preserving full version history
- Exposes version diffs and history for any node through the REST API
- Attributes configuration changes to specific users via Git blame integration
- Captures change events in real time through a syslog listener that records timestamps and user identity

## Device and Model Support

- Includes handlers for 130+ network OS types covering a wide range of vendors and platforms
- Applies credentials and privileged-mode access settings per device model or group
- Merges system-wide and user-specific YAML configuration files in a defined order

## Event Hooks and Integration

- Fires hooks on configurable events including fetch completion and configuration changes
- Supports hook types for running external commands, posting to HTTP endpoints, and sending notifications to messaging platforms
- Synthetic syslog messages can be directed at the listener to simulate change events for testing

## Constraints

- Must be run as a dedicated non-root user; running as root is not supported
- Requires a pre-initialized Git repository accessible by the service user when using Git-backed output
- Thread count must be manually tuned to ensure the retrieval interval is met; no automatic hard concurrency cap is enforced
- The REST API does not support TLS natively; securing the endpoint requires an external reverse proxy
- No built-in metrics or monitoring endpoint is provided; observability relies on external tooling or log parsing

## Constraints / What it can't do
- Must NOT be run as root; a dedicated non-root system user is required
- Requires Ruby runtime and optional gems for web UI and script extensions
- Supported only on Debian 12+, Ubuntu 22.04+, Rocky Linux 9+, RHEL, Fedora, FreeBSD 14.2+ (or from source)
- No documented hard cap on concurrent devices, but thread count must be tuned to meet retrieval interval
- Git output backend requires a pre-initialized Git repository accessible by the oxidized user
