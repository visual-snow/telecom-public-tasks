# Eclipse BaSyx

**Repo:** https://github.com/eclipse-basyx/basyx-java-server-sdk    **License:** MIT    **Language:** Java

## TL;DR
Industry 4.0 Asset Administration Shell implementation for digital twins. Provides off-the-shelf server/client SDKs with REST APIs for AAS and submodel interaction, supporting InMemory and MongoDB backends.

## What it provides
asset-administration-shell-server, digital-twin-registry, rest-api-server, submodel-repository, aas-repository, mqtt-broker-integration, opcua-server, concept-description-repository

## What it needs
mongodb, docker-runtime, mqtt-broker

## Protocols
HTTP REST (DotAAS Part 2 V3 OpenAPI — primary interface for all components), MQTT (eclipse-mosquitto broker; eventing feature for AAS Repository and Submodel Repository), Apache Kafka (optional event sink for AAS Registry and Submodel Registry — release variants kafka-mongodb, kafka-mem), OPC-UA (referenced in project description; not wired into the minimal compose stack)

## Capability
Eclipse BaSyx Java V2 SDK is an Industry 4.0 platform that provides off-the-shelf Asset Administration Shell server components fully compliant with DotAAS Part 1 and 2 V3. It enables digital twin infrastructure through composable, containerised services for AAS and Submodel storage, discovery, and registration. The platform ships client SDKs alongside each server component for programmatic access.

## Asset Administration Shell Services

- Hosts AAS Repository, Submodel Repository, and Concept Description Repository as independent services or as a single aggregated environment
- Exposes all components through a DotAAS Part 2 V3 REST API with auto-generated OpenAPI specifications and interactive Swagger UI per component
- Supports pre-loading of AAS environments from XML, JSON, and AASX files at startup
- Provides an AAS Registry and Submodel Registry for lifecycle-aware endpoint tracking, with event output modes routed to structured logs or Kafka topics
- Offers an AAS Discovery Service for asset-ID-to-AAS-descriptor resolution
- Includes a browser-based Web UI for human-readable inspection of shells and submodels
- Supports MQTT eventing on AAS and Submodel Repositories for real-time change notifications

## Persistence and Configuration

- Runs in volatile in-memory mode or durable MongoDB-backed mode, switchable via a single property
- All Spring Boot configuration properties are overridable through environment variables, requiring no file edits at runtime
- Auto-registration and auto-discovery integration URLs are configurable per repository component
- CORS policy, MongoDB connection, and MQTT broker settings are all externally configurable

## Observability

- Health status available on every component via Spring Boot Actuator health endpoint
- MongoDB and MQTT infrastructure containers include dedicated readiness probes

## Constraints

- Only DotAAS V3 AAS formats are supported; V1 and V2 formats are incompatible with this SDK generation
- Upload file size is capped by Spring multipart limits (1 MB per file, 10 MB per request by default) and must be raised explicitly for large environments
- Duplicate Identifiable IDs across pre-loaded environments cause startup errors; Concept Descriptions are silently deduplicated as an exception
- OPC-UA server integration is not wired up in the default stack and requires additional custom configuration
- No built-in authentication or authorization is enabled in the minimal setup; OAuth2 or Keycloak must be configured separately for secured deployments
- No simulation or device-emulator component is included; AAS data must be supplied through file pre-configuration or REST API calls

## Constraints / What it can't do
- Requires DotAAS V3 compliance — V1/V2 AAS formats are not supported by this SDK generation
- AASX / JSON / XML upload file size is limited by spring.servlet.multipart.max-file-size (default 1 MB) and max-request-size (default 10 MB); must be raised for large environments
- Duplicate Identifiable IDs across pre-configured environments cause an error (ConceptDescriptions are silently deduplicated)
- Sub-agents / teammates cannot spawn further sub-agents; orchestration must chain from the lead session
- No built-in OPC-UA server endpoint in the minimal compose stack — OPC-UA integration requires additional custom configuration
