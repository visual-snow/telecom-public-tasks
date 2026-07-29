# Anteon (Ddosify)

**Repo:** https://github.com/getanteon/anteon    **License:** AGPL-3.0    **Language:** Go

## TL;DR
eBPF-based Kubernetes monitoring and performance testing platform with no-code scenario builder and automatic service map generation.

## What it provides
http-load-testing, ebpf-monitoring, service-map-generation, traffic-generation, web-dashboard, performance-testing, no-code-scenario-builder, kubernetes-observability

## What it needs
k8s-cluster, linux-kernel-5.4+, ebpf-support, docker-engine

## Protocols
HTTP, HTTPS, HTTP/2

## Capability
Anteon (formerly Ddosify) is an eBPF-based Kubernetes monitoring and load-testing platform. It auto-generates service maps of Kubernetes clusters without code instrumentation and runs scenario-based performance tests through a no-code scenario builder. The platform combines a CLI load engine with a self-hosted web UI backed by time-series metrics storage and async task workers.

## Load Testing

- Sends HTTP, HTTPS, and HTTP/2 requests against one or more target endpoints
- Supports linear, incremental, and waved load profiles to simulate constant, ramping, or oscillating traffic
- Runs multi-step scenario flows with correlation between steps, CSV test data injection, cookie handling, and assertions
- Parameterizes URLs, headers, bodies, and auth fields with dynamic random variables
- Debug mode executes a single iteration with verbose curl-like output for request inspection

## Measurement and Observability

- Reports total iteration count, pass/fail rate, average request duration, and per-step response times and status codes
- Captures real-time Kubernetes cluster CPU, memory, disk, and network usage
- Maps service-to-service latency via eBPF instrumentation without modifying application code
- Detects slow SQL queries from observed cluster traffic
- Exposes Prometheus metrics scraped from all backend services with a 10-day time-series retention window

## Configuration

- CLI accepts flags for target URL, iteration count, duration, HTTP method, request body, headers, auth, timeout, proxy, output format, and load type
- Accepts a JSON scenario config file for multi-step flows, enabling reuse and version control of test definitions
- Environment shared across all backend services via a single env file

## Constraints

- Protocol support is limited to HTTP, HTTPS, and HTTP/2; gRPC and WebSocket are not supported
- eBPF-based service mapping requires a Linux kernel with eBPF support and is unavailable on Windows or macOS nodes
- Kubernetes monitoring requires the Alaz eBPF agent to be deployed separately into the target cluster
- CLI output is limited to standard text and JSON formats; no native HTML or PDF reporting is available
- No built-in distributed tracing integration (OpenTelemetry, Jaeger, or Zipkin)
- No authentication or access controls are documented for the self-hosted web interface

## Constraints / What it can't do
- Supports only HTTP, HTTPS, and HTTP/2 protocols; other protocols listed as 'on the way'
- Self-hosted stack requires Docker and Docker Compose; Kubernetes monitoring requires deploying the Alaz eBPF agent separately into the target cluster
- eBPF-based service map requires Linux kernel with eBPF support; not available on Windows or macOS nodes
- CLI output formats limited to stdout and stdout-json; no native HTML/PDF report
- Minimum Go 1.18 required to build from source
- Low iteration count with long duration may cause the test to finish earlier than expected (linear mode)
