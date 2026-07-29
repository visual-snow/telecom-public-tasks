# P4 Behavioral Model (bmv2)

**Repo:** https://github.com/p4lang/behavioral-model    **License:** Apache-2.0    **Language:** C++

## TL;DR
The reference P4 software switch. Takes JSON from P4 compiler and interprets it to implement packet-processing behavior. Includes simple_switch, simple_switch_grpc, and psa_switch targets.

## What it provides
p4-software-switch, programmable-dataplane, p4runtime-server, packet-processing-pipeline, simple-switch-target, psa-switch-target, thrift-control-plane, grpc-control-plane

## What it needs
p4-compiler-output, p4c-json-artifacts, control-plane-application, linux-host

## Protocols
P4_16, P4_14, Thrift RPC (control plane communication), Nanomsg IPC (event distribution), gRPC (simple_switch_grpc variant)

## Capability
BMv2 is the reference software switch for the P4 language, designed to interpret compiler-generated JSON files and implement packet-processing pipelines in software. It serves as a development and testing platform for P4 programs written in both P4_14 and P4_16, supporting multiple target architectures. The toolset includes a runtime CLI for table population, a debugger for packet-level inspection, and a nanomsg client for real-time event consumption.

## Switch Targets

- Primary target implementing the v1model architecture for P4_16 programs
- gRPC-enabled variant that supports dynamic module loading at runtime
- Experimental target implementing the PSA architecture
- Example targets demonstrating multicast engine configurations

## Control Plane

- Thrift RPC server for runtime table population and multicast programming
- gRPC interface available through the grpc-enabled variant
- Runtime CLI for interactive table management and multicast group programming

## Observability

- Event logger that broadcasts table hits, misses, and parser transitions over nanomsg IPC
- Integrated debugger for runtime packet-level inspection
- Nanomsg client interface for consuming real-time switch events

## Configuration

- Thrift RPC server port is configurable at launch
- Event logging, the debugger, and dynamic module loading are each individually toggleable via flags
- Switch ports are bound to host network interfaces at startup
- Build-time flags control optional subsystems including gRPC, Thrift, debugging support, and stack features

## Constraints

- Not suitable for production use; throughput and latency are significantly lower than hardware switches
- P4_14 direct registers are not supported
- PSA architecture implementation is experimental and not fully mature
- Variable-length fields wider than 32 bits were only recently introduced
- No auto-generated per-program code, which limits runtime efficiency by design

## Constraints / What it can't do
- Not production-grade: significantly lower throughput and latency than hardware switches
- P4_14 direct registers are unsupported
- PSA architecture support is tentative and not fully mature
- No auto-generated per-program code (design decision; limits runtime efficiency)
- Variable-length fields beyond 32 bits only recently added
