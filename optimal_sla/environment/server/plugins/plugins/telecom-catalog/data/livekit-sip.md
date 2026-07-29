# LiveKit SIP

**Repo:** https://github.com/livekit/sip    **License:** Apache-2.0    **Language:** Go

## TL;DR
SIP to WebRTC bridge for LiveKit, connecting telephony networks with WebRTC-based communication rooms. Supports dialing in/out, DTMF, and digest authentication.

## What it provides
sip-digest-authentication, sip-inbound-trunk, dtmf-support, config-mutation, sip-outbound-trunk, rtp-media-handling, telephony-room-integration, webrtc-bridge, sip-gateway

## What it needs
redis, livekit-server, udp-host-networking, sip-trunking-provider

## Protocols
SIP (Session Initiation Protocol), WebRTC, RTP (Real-time Transport Protocol), DTMF (touch tone / RFC 2833), Opus (audio codec via libopus), Digest Authentication

## Capability
LiveKit SIP is a SIP-to-WebRTC bridge that connects telephony networks to LiveKit rooms via SIP trunking. It runs alongside a LiveKit server instance, enabling standard phone callers to participate in real-time audio rooms as full room participants. The service uses Redis for session state and inter-service coordination between the SIP bridge and the LiveKit server.

## Inbound Calls
- Accepts incoming SIP INVITE requests from external telephony endpoints
- Routes callers into LiveKit rooms according to configurable SIP Dispatch Rules
- Dispatch Rules must be provisioned via the LiveKit server API before inbound routing is active

## Outbound Calls
- Sends SIP INVITE requests to external SIP endpoints
- Outbound SIP Trunks must be configured via the LiveKit server API before use

## Protocol Support
- Speaks SIP for call signaling and RTP for media transport
- Supports DTMF tone signaling via RFC 2833
- Encodes audio using the Opus codec

## Authentication
- Supports SIP Digest Authentication for trunk-level credential validation

## Observability
- Exposes a Prometheus metrics endpoint for operational monitoring
- Provides an HTTP health check endpoint for liveness probing
- Supports configurable log verbosity levels

## Constraints
- Requires a publicly reachable IP address so remote SIP peers can initiate connections; deployments behind NAT must enable the external IP discovery setting
- Redis must be the same shared instance used by the LiveKit server — a separate Redis instance will break session coordination
- SIP Trunks and SIP Dispatch Rules must be provisioned before any calls can be routed; the service has no built-in default routing
- Audio only — no video support; the bridge does not transcode video media
- No built-in SRTP or TLS transport security for SIP signaling

## Constraints / What it can't do
- Must expose a public IP address for remote SIP peers to connect; use_external_ip must be set in containerized/cloud deployments
- Requires host networking (--network host) in Docker due to large UDP port range (5060 + 10000-20000) that Docker cannot efficiently NAT
- Redis must be the same instance shared with livekit-server — not a separate Redis
- SIP Trunk and SIP Dispatch Rule must be provisioned via livekit-server API or livekit-cli before calls can be routed
- Built in Go; libopus (plus libopusfile, libsoxr) must be installed natively for non-Docker builds
