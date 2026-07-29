# pyATS Docker

**Repo:** https://github.com/ciscotestautomation/pyats-docker    **License:** Apache-2.0    **Language:** Python

## TL;DR
Official Cisco pyATS test automation framework Docker image. Includes pyATS/Genie libraries for network device testing including NETCONF, RESTCONF, CLI, and gNMI interfaces.

## What it provides
netconf-client, restconf-client, gnmi-client, cli-automation, snmp-client, network-test-automation, genie-parsers, yang-model-validation, multi-vendor-device-testing, test-reporting-dashboard

## What it needs
real-network-devices, device-credentials, testbed-yaml-config, docker-runtime

## Protocols
SSH (openssh-client installed for device connectivity), ICMP/ping (iputils-ping installed), Telnet (telnet client installed)

## Capability
This sandbox provides Cisco's pyATS (Python Automated Test Systems) framework running in a pre-configured Python virtual environment. It is designed for network test automation workflows, supporting device connectivity via SSH, Telnet, and ICMP. The full image variant includes the Genie and unicon libraries for richer device interaction and parsing.

## Test Execution

- Run pyATS job files using the easypy test runner from the command line
- Execute jobs directly or drop into an interactive Python shell for ad-hoc scripting
- Capture pass/fail results from job output; no built-in metrics export

## Device Connectivity

- Connect to network devices over SSH, Telnet, or ICMP
- Full variant includes Genie parsers and unicon connection libraries for structured device interaction
- Base image provides clients only; no simulated or virtual devices are bundled

## Environment Customization

- Auto-install additional Python packages by supplying a requirements file at container start
- Run custom initialization logic (repository clones, key scanning, dev installs) via a bash init script
- Initialization runs once per container lifecycle, guarded by a sentinel file

## Execution Modes

- Interactive Python shell (default)
- Bash shell for manual exploration
- Direct job execution for automated test runs
- Alpine-based variant available for lighter footprint; ARM64 variant available for compatible hardware

## Constraints

- Initialization scripts run only once per container lifecycle; starting a fresh container is required to re-trigger them
- No simulated network devices are included — real or separately provisioned devices must be reachable for end-to-end test execution
- No pre-built multi-service topology is provided; multi-container orchestration is the user's responsibility
- No built-in test result export integrations (such as JUnit XML or time-series formats) are available out of the box

## Constraints / What it can't do
- One-time initialization: /pyats/.initialized sentinel prevents requirements.txt and workspace.init from re-running on container restart — must start a fresh container to re-trigger init
- No docker-compose.yml provided in the repository — single-container usage only; multi-container orchestration must be user-defined
- Workspace volume (/pyats) declared as Docker volume, so container content persists between reloads but init scripts only execute once per container lifecycle
- Network device connections depend on external device availability — the image provides SSH/Telnet clients but no simulated device environment
