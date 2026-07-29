# nfdump

**Repo:** https://github.com/phaag/nfdump    **License:** BSD-3-Clause    **Language:** C

## TL;DR
Powerful suite of tools for collecting, processing, and analyzing NetFlow, IPFIX, and sFlow data from network devices.

## What it provides
netflow-collection, ipfix-collection, sflow-collection, flow-data-analysis, flow-data-processing, packet-capture, traffic-analytics, flow-export

## What it needs
netflow-exporter, network-device-or-probe, linux-host

## Protocols
NetFlow v1, NetFlow v5, NetFlow v7, NetFlow v9, IPFIX (IP Flow Information Export), sFlow v4, sFlow v6, NSEL (Network Event Security Logging) via NetFlow v9, NAT Event Logging via NetFlow v9, JunOS NAT Event Logging (optional build)

## Capability
nfdump is a suite of command-line tools for collecting, storing, and analyzing network flow data from NetFlow, IPFIX, and sFlow sources. It combines high-performance capture daemons with a flexible filtering and aggregation engine, making it suited for post-hoc traffic analysis at scale.

## Collection

- Captures NetFlow v1, v5, v7, v9, and IPFIX streams via a dedicated collector daemon
- Captures sFlow v4 and v6 streams via a separate collector daemon
- Converts pcap files or live packet captures into flow records
- Supports NSEL and NAT Event Logging extensions carried over NetFlow v9

## Analysis

- Filters stored flow records using tcpdump-style filter expressions
- Aggregates flows on any flow element or combination of elements
- Generates statistics and summaries over arbitrary flow fields
- Outputs results as plain text, CSV, JSON, or user-defined format strings
- Exports metrics to InfluxDB and Prometheus

## Enrichment

- Annotates flows with IP geolocation and autonomous system number data
- Flags flows associated with Tor exit nodes
- Anonymizes IP addresses using the CryptoPAn algorithm
- Optionally fingerprints TLS sessions using JA4

## Replay and Maintenance

- Re-emits stored flow records to another collector for forwarding or testing
- Manages expiration and rotation of binary flow data files
- Supports multiple compression codecs for stored files

## Constraints

- NetFlow v5/v7 use 32-bit on-wire counters, which can overflow on high-bandwidth links; nfdump mitigates this with 64-bit internal storage but cannot recover already-lost precision
- Binary flow files are architecture-dependent and are not portable between big-endian and little-endian systems without explicit conversion
- Flow files written in the legacy 1.6.x format are readable only by the analysis binary, not by collector daemons
- Collector daemons require elevated privileges to bind to ports below 1024
- No built-in access control is provided for collector endpoints; isolation must be enforced at the network or OS level

## Constraints / What it can't do
- NetFlow v5/v7 use 32-bit on-wire counters; overflow risk on high-bandwidth links (mitigated by 64-bit internal storage)
- Binary file format is architecture-dependent (endianness); files are not portable across big-endian/little-endian systems without conversion
- Legacy nfdump-1.6.x file format is only readable by the nfdump binary, not by collector daemons
- Root privileges required to bind collector daemons to ports below 1024
- No built-in access control; network-level filtering must be handled by the host OS or firewall
