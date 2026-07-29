# Artillery

**Repo:** https://github.com/artilleryio/artillery    **License:** MPL-2.0    **Language:** JavaScript

## TL;DR
Complete load testing platform supporting HTTP, GraphQL, WebSocket, Socket.io, gRPC, and Kinesis with serverless distributed execution.

## What it provides
websocket-load-testing, http-load-testing, browser-automation-testing, distributed-load-testing, graphql-load-testing, multi-protocol-testing, traffic-generation, load-testing, metrics-reporting, api-stress-testing, scenario-based-testing, performance-benchmarking, grpc-load-testing

## What it needs
nodejs-runtime, target-api-endpoint, aws-credentials, k8s-cluster

## Protocols
HTTP, HTTPS, WebSocket, Socket.io, gRPC, AWS Kinesis, GraphQL (over HTTP)

## Capability
Artillery is a cloud-native, open-source load and performance testing platform installed via npm. It supports HTTP, HTTPS, WebSocket, Socket.io, gRPC, GraphQL, and AWS Kinesis, enabling load tests against a broad range of service types. Tests run locally by default and can scale out to AWS Lambda, AWS Fargate, or Azure ACI without custom DevOps infrastructure.

## Load Generation

- Define virtual user scenarios in YAML, specifying phases (ramp-up, sustained load, spike) and per-request flows
- Override the target URL, select named environments, or inject variables at runtime without modifying test scripts
- Use CSV payload files to drive data-varied requests across virtual users
- Run a single virtual user in solo mode for smoke testing and debugging before scaling up

## Measurement and Observability

- Capture response latency percentiles (p50, p95, p99, p999), request rate, and virtual user lifecycle counts
- Record HTTP status code distributions and per-endpoint metric breakdowns
- Publish metrics to Datadog, New Relic, CloudWatch, Prometheus, Honeycomb, Dynatrace, Splunk, or any OpenTelemetry-compatible backend
- Compute Apdex scores to express user satisfaction thresholds as a single numeric value

## Assertions and SLO Enforcement

- Add HTTP response assertions (status codes, body content, headers) via the expect plugin
- Define SLO thresholds with the ensure plugin; the test process exits non-zero when thresholds are breached, integrating cleanly with CI/CD pipelines

## Test Composition

- Compose reusable test definitions from multiple input scripts merged at runtime
- Generate synthetic payload data for virtual users without maintaining external fixture files

## Constraints

- Distributed cloud runs require valid AWS or Azure credentials in the execution environment; no credential injection is provided by the sandbox.
- The gRPC and Kinesis engines are not bundled with the core package and must be installed separately before use.
- Cloud platform execution (AWS Lambda, Fargate, Azure ACI) uses multiply mode, which replicates the full scenario load per worker rather than dividing it, so total load scales multiplicatively with worker count.
- There is no built-in fault or chaos injection; latency simulation, forced error rates, and network partition testing require external tooling.
- No built-in dashboard UI is included; metrics visualization depends on external systems such as Grafana or a connected observability backend.

## Constraints / What it can't do
- No docker-compose file is provided; the official Dockerfile (node:22-bookworm-slim base) must be built manually — there is no pre-baked multi-service compose setup.
- Azure Fargate and ACI platforms are licensed under BSL, not MPL 2.0; commercial/production use on Azure requires a paid license.
- gRPC and Kinesis engines are not bundled in @artilleryio/int-core — they require separate community or third-party engine packages (e.g., artillery-engine-grpc) to be installed alongside artillery.
- Playwright browser load testing requires Chromium to be installed via `npx playwright install --with-deps chromium`; the base Docker image pre-installs this but it adds significant image size.
- Distributed cloud runs require AWS credentials (IAM, S3, SQS, Lambda/ECS/SSM) or Azure credentials to be available in the execution environment.
- The --count flag's distribute mode is local-only; cloud platforms always use multiply mode, which replicates the full scenario load per worker rather than splitting it.
