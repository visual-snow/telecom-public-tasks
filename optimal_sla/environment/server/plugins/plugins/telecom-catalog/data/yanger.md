# yanger

**Repo:** https://github.com/mbj4668/yanger    **License:** Apache-2.0    **Language:** Erlang

## TL;DR
Extensible YANG validator written in Erlang by the creator of pyang. Faster than pyang for large module sets. Supports plugins for Swagger/OpenAPI generation.

## What it provides
yang-validation, yang-to-yin-conversion, openapi-generation, swagger-plugin, dsdl-schema-generation, yang-linting

## What it needs
erlang-runtime, yang-modules

## Protocols
YANG (RFC 7950) — primary data modeling language parsed and validated, RESTCONF (RFC 8040) — restconf plugin generates RESTCONF-compatible output, Swagger/OpenAPI 2.0 — swagger plugin converts YANG to Swagger JSON, YIN — XML-based alternate YANG syntax (input and output), SMIv2 — SNMP SMIv2 module support via yanger_smiv2 plugin

## Capability
Yanger is an extensible YANG module validator written in Erlang that parses and validates YANG data models against RFC 7950. It supports format conversion and schema transformations through a plugin architecture, making it useful for tasks that involve verifying, converting, or restructuring YANG modules.

## Validation

- Parses and validates YANG modules, reporting errors and warnings with line numbers and error codes
- Supports strict compliance mode to enforce tighter YANG rules beyond the default checks
- Warnings can be promoted to errors, and individual warning categories can be suppressed or enabled
- Applies deviation modules to a base schema before validation

## Format Conversion

- Converts YANG modules to tree, YIN (XML), Swagger/OpenAPI 2.0 JSON, or canonical YANG output
- Accepts YIN (XML) as input in addition to standard YANG syntax
- Writes output to a file or to standard output

## Schema Transformation

- Applies expand transform to inline groupings and typedefs before output
- Applies restconf transform to produce RESTCONF-compatible schema representations
- Filters schema nodes by YANG status: current, deprecated, or obsolete

## Feature and Conformance Control

- Enables or disables named YANG features per module before validation or conversion
- Sets module conformance to implement or import, affecting which checks apply
- Supports SMIv2 module input via a dedicated plugin

## Constraints

- Validates schema structure only; does not validate JSON or XML instance documents against a schema
- Operates exclusively as a CLI batch tool with no daemon mode, REST API, or interactive interface
- Not all output format and transform combinations are valid; restconf transform requires a subsequent format plugin to produce output
- Module resolution depends on a correctly configured search path; missing path entries cause resolution failures
- Feature flag syntax requires the module name prefix; unrecognized features produce warnings unless explicitly ignored
- Plugin discovery requires plugins to be on the Erlang code path or provided via the plugin directory flag at invocation time

## Constraints / What it can't do
- Requires Erlang runtime and libxml2 at runtime; no pure-binary distribution
- Docker image based on erlang:23-alpine; YANG_MODPATH must include bundled modules directory or module resolution fails
- Plugin discovery requires plugins to be on the Erlang code path or specified via -P; no hot-reload
- Output format and transform combinations are not all valid; e.g., restconf transform requires subsequent format plugin
- Feature flags (-F) use module:feature syntax; unknown features cause warnings unless --ignore-unknown-features is set
- Max line length of 80 chars enforced in codebase; no tabs — contributors must follow this for patches to be accepted
