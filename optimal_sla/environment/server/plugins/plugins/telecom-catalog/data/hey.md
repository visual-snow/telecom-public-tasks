# hey

**Repo:** https://github.com/rakyll/hey    **License:** Apache-2.0    **Language:** Go

## TL;DR
Lightweight HTTP load generator and ApacheBench replacement supporting HTTP/2, concurrent workers, and custom headers.

## What it provides
http-load-generation, http2-support, concurrent-traffic-generation, latency-measurement, throughput-benchmarking

## What it needs
http-target-server

## Protocols
HTTP/1.1, HTTP/2 (via -h2 flag), HTTPS (TLS), HTTP proxying (via -x host:port)

## Capability
hey is a lightweight CLI HTTP load generator designed as a modern replacement for ApacheBench. It sends a configurable number of concurrent requests to a target URL and reports latency and throughput statistics. Written in Go, it ships as a single self-contained binary with no runtime dependencies.

## Load Generation Modes

- Fixed-count mode runs exactly N requests, defaulting to 200 total
- Duration mode runs for a specified wall-clock time window, overriding the request count
- Rate-limited mode caps requests per second per worker to control throughput precisely
- CSV reporting mode emits one row per request for offline analysis

## Protocol Support

- HTTP/1.1 and HTTPS with TLS out of the box
- HTTP/2 available as an opt-in flag
- HTTP proxy forwarding supported via a host and port argument

## Request Configuration

- Concurrency level (number of parallel workers) is independently configurable from total request count
- HTTP method, headers, body string or body file, and Content-Type are all settable per run
- Basic authentication credentials can be supplied as a single argument
- Host header override is supported for virtual hosting scenarios
- Keep-alive, compression negotiation, and redirect following can each be disabled independently
- Number of CPU cores used by the process is configurable

## Measurement and Output

- Reports total requests, success count, and failure count
- Calculates requests per second and response latency distribution including mean, min, max, and percentiles
- Breaks down response status codes across the run
- Provides per-phase timing: DNS lookup, TCP connection establishment, and time to first byte

## Constraints

- The concurrency level must not exceed the total request count; the tool exits with an error if it does
- hey is a pure HTTP client and cannot load-test non-HTTP protocols such as gRPC, WebSocket, or raw TCP
- All load originates from a single process on one machine; there is no distributed or multi-node mode
- Output goes to standard out only; there is no built-in persistence, dashboard, or real-time progress display
- There is no warm-up phase, ramp-up concurrency control, think time between requests, or request sequencing

## Constraints / What it can't do
- Total requests (-n) must not be smaller than the concurrency level (-c); hey will error if n < c
- hey is a pure HTTP client — it cannot load-test non-HTTP protocols (TCP, gRPC, WebSocket)
- No built-in result persistence; output goes to stdout only (redirect to file for storage)
- No distributed/multi-node mode; all load originates from a single process on one machine
- Docker image is built FROM scratch with no shell — cannot be exec'd into or used interactively beyond the entrypoint
