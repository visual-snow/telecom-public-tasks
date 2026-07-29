# Netopeer2

**Repo:** https://github.com/cesnet/netopeer2    **License:** BSD-3-Clause    **Language:** C

## TL;DR
Full-featured NETCONF server and CLI client toolset by CESNET. Second generation of the Netopeer project, built on libnetconf2 and sysrepo. Reference NETCONF implementation widely used for testing and development.

## What it provides
netconf-cli-client, netconf-server, mock-network-device, ssh-transport, config-mutation, netconf-event-notifications, yang-datastore, nacm-access-control, yang-validation, netconf-call-home, nmda-support, tls-transport, sysrepo-integration

## What it needs
sysrepo, libnetconf2, libyang, openssl, ssh-server

## Protocols
NETCONF 1.0 (RFC 4741), NETCONF 1.1 (RFC 6241), NETCONF over SSH (RFC 6242), NETCONF over TLS (RFC 7589), NETCONF Call Home via SSH and TLS (RFC 8071), NETCONF Event Notifications (RFC 5277), NETCONF Event Notifications v2 (RFC 8639, 8640, 8641), YANG module library (RFC 8525), NETCONF monitoring (RFC 6022), NETCONF access control NACM (RFC 8341), With-defaults capability (RFC 6243)

## Capability
# Sandbox Capabilities

Netopeer2 is a NETCONF server and CLI client toolset backed by a sysrepo YANG datastore. It provides a standards-compliant reference implementation of NETCONF for network configuration management tasks. The sandbox does not include traffic generation, fault injection, metrics export, or a web interface — management is exclusively through NETCONF sessions and a command-line client.

## Protocol Support

- NETCONF 1.0 and 1.1
- NETCONF over SSH and TLS transports
- NETCONF Call Home (server-initiated connections to a client)
- NETCONF Event Notifications, including subscription and push models
- NETCONF monitoring and YANG module library introspection

## Configuration Management

- SSH public key and keyboard-interactive authentication
- TLS mutual certificate authentication
- NACM access control rules governing read and execute permissions per user
- Additional YANG modules installable into the datastore at runtime
- Server operates in daemon mode, interactive CLI client mode, or Call Home mode

## Observability

- NETCONF session state inspectable via the IETF NETCONF monitoring YANG module
- Code coverage instrumentation available for test and validation workflows

## Constraints

- TLS transport and Call Home require manual XML configuration and are not active out of the box
- NACM is enabled by default; non-recovery users are restricted to read and execute operations until access control rules are explicitly modified
- No fault injection, network impairment, or load simulation capabilities are present
- No metrics export interfaces — there is no Prometheus endpoint, SNMP agent, or equivalent

## Constraints / What it can't do
- Non-SSH connection methods (TLS, Call Home) require manual XML configuration — not auto-configured at startup
- Does not override existing sysrepo module installations or configuration present in the datastore
- Cross-compilation requires explicit environment setup
- NACM is enabled by default; non-recovery users have read/execute-only access until explicitly modified
- Depends on external libraries (libyang, libnetconf2, sysrepo, OpenSSL) that must be installed separately or present in the container
