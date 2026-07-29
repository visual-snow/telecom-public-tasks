# Rousette

**Repo:** https://github.com/cesnet/rousette    **License:** BSD-3-Clause    **Language:** C++

## TL;DR
Full RESTCONF server for sysrepo with XML/JSON encoding, YANG module library access, data retrieval/edits, RPC execution, NACM access control, and NETCONF notification streams.

## What it provides
netconf-restconf-bridge, xml-json-encoding, rpc-execution, config-mutation, yang-datastore, nacm-access-control, yang-module-library, netconf-notification-streams, restconf-server

## What it needs
sysrepo, netopeer2, nghttpx-proxy, libyang, cpp20-compiler

## Protocols
HTTP/2 (cleartext, prior-knowledge), RESTCONF (RFC 8040), YANG module library (RFC 8525), NMDA datastore access (RFC 8527), YANG Patch (RFC 8072), NACM access control (RFC 8341), NETCONF notification streams, IETF Subscribed Notifications (RFC 8639)

## Capability
Rousette is a RESTCONF server (RFC 8040) built on top of sysrepo, providing standards-based HTTP/2 access to YANG-modeled datastores. It supports XML and JSON encoding, NACM access control, and NETCONF notification streams. The server is designed to run behind a reverse proxy that handles TLS termination.

## Protocols and Standards

- RESTCONF over cleartext HTTP/2 (prior-knowledge)
- YANG module library access per RFC 8525
- NMDA datastore operations per RFC 8527
- YANG Patch support per RFC 8072
- NACM access control per RFC 8341
- NETCONF notification streams and IETF Subscribed Notifications per RFC 8639

## Authentication and Access Control

- HTTP Basic authentication via PAM
- Anonymous access mode available when no Authorization header is presented, subject to NACM rules
- NACM rules configured through the ietf-netconf-acm YANG model in sysrepo

## Datastore Operations

- Read and write access to running, candidate, startup, and operational datastores via sysrepo
- YANG Patch for atomic multi-edit operations
- YANG module library introspection endpoint

## Logging and Observability

- Structured logging to stdout, syslog, or systemd journal via spdlog
- Sysrepo operation timeout configurable at startup via CLI flag
- No built-in metrics or health-check endpoint

## Constraints

- TLS termination is not implemented; a reverse proxy is required for HTTPS
- TLS certificate-based client authentication is not supported
- Last-Modified and ETag collision-prevention headers are not implemented
- with-operational-default and with-origin NMDA capabilities are not implemented
- Binds only to the IPv6 loopback address by default; external access requires a reverse proxy
- Requires Linux; PAM integration and test isolation rely on Linux-specific kernel features
- Anonymous access requires carefully ordered NACM rules to function correctly

## Constraints / What it can't do
- TLS termination is NOT implemented; a reverse proxy is required for HTTPS
- TLS certificate authentication is NOT supported
- Last-Modified and ETag headers for edit collision prevention are NOT implemented
- with-operational-default and with-origin NMDA capabilities are NOT implemented
- Binds only to ::1 (IPv6 loopback) by default; external access requires reverse proxy or code change
- Requires Linux (uses unshare/mount for test isolation; PAM is Linux-specific)
- Requires C++20 compiler (GCC 10+ or clang 10+) and CMake 3.19+
- Anonymous access requires very specific NACM rule ordering to be enabled
