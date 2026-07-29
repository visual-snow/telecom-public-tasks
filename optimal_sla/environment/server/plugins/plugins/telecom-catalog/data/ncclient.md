# ncclient

**Repo:** https://github.com/ncclient/ncclient    **License:** Apache-2.0    **Language:** Python

## TL;DR
Python library for NETCONF clients. Facilitates client-side scripting and application development around the NETCONF protocol (RFC 6241). Supports vendor extensions for Juniper, Cisco, Huawei, Nokia, and others.

## What it provides
netconf-client, yang-rpc-execution, vendor-extension-support, netconf-session-management, python-netconf-library

## What it needs
netconf-server, ssh-target-device, network-device-simulator

## Protocols
NETCONF (RFC 6241) over SSH (port 830 default), NETCONF 1.0 and 1.1, SSH via Paramiko or ssh-python (libssh)

## Capability
ncclient is a Python library for client-side NETCONF scripting and application development. It provides a high-level API for connecting to and managing network devices via NETCONF over SSH, supporting both synchronous and asynchronous RPC dispatch.

## Connection and Session Management
- Establishes and manages NETCONF sessions to remote devices over SSH
- Supports password and key-based authentication
- Reads OpenSSH configuration files for connection settings
- Controls SSH host key verification behavior
- Configures session timeouts and other manager-level parameters

## NETCONF Operations
- Executes standard NETCONF RPCs: get, get-config, edit-config, copy-config, delete-config, lock, unlock, commit, discard-changes, close-session, kill-session
- Supports NETCONF 1.0 and NETCONF 1.1 protocol versions
- Dispatches RPCs synchronously by default or asynchronously when configured

## Vendor Device Support
- Selects vendor-specific handlers for Juniper, Cisco, Huawei, and other network device families
- Adapts RPC behavior and response parsing to device-specific quirks

## XML and Data Handling
- Constructs and parses NETCONF XML payloads
- Provides utilities for working with YANG-modeled data returned in XML form

## Constraints
- Requires a live NETCONF-capable device or server at connect time — no built-in mock or simulator is provided
- SSH is the only supported transport — NETCONF over TLS and SOAP transports are not supported
- Mandatory runtime dependencies must be present; a minimum Python version and later require the updated async API introduced in a prior major release
- No built-in YANG schema validation or RESTCONF support

## Constraints / What it can't do
- Requires a live NETCONF-capable device or server at connect time — no built-in mock server or simulator is included
- Python 2.7 or Python 3.5+ required; Paramiko 1.7+ and lxml 3.3.0+ are mandatory runtime dependencies
- SSH transport only — does not support NETCONF over TLS or SOAP transports
- async keyword renamed to async_mode in 0.6.0; code using older API is incompatible with Python 3.7+
