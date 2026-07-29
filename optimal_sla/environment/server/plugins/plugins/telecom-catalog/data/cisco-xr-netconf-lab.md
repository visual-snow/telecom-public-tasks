# Cisco XR NETCONF Lab

**Repo:** https://github.com/ciscodevnet/xr-netconf-lab    **License:** Apache-2.0    **Language:** Jupyter Notebook

## TL;DR
Jupyter-based lab for practicing NETCONF functionalities on Cisco IOS-XR. Includes Docker containers for telemetry collection and monitoring with model-driven telemetry data.

## What it provides
time-series-metrics, jupyter-notebook-lab, netconf-client, web-dashboard, config-mutation, yang-datastore, traffic-generation, streaming-telemetry, model-driven-telemetry, grpc-telemetry-pipeline

## What it needs
cisco-iosxr-device, devnet-sandbox-access, influxdb, grafana

## Protocols
NETCONF over SSH (port 830), SSH (port 22, device management), gRPC no-TLS (port 57777, model-driven telemetry streaming from IOS-XR to Telegraf), HTTP (InfluxDB API on port 8086, Chronograf UI on port 8888), HTTPS (Jupyter Lab on port 8443)

## Capability
The Cisco XR NETCONF Lab is a Jupyter-based hands-on environment for learning NETCONF/YANG and building Python NETCONF clients against a live Cisco IOS-XR device. It pairs interactive notebook exercises with a model-driven telemetry stack so that interface statistics streamed from the router can be visualised while exercises run. The lab targets network engineers and developers who need practical experience writing NETCONF RPCs and consuming real-time telemetry data.

## NETCONF Operations

- Send NETCONF RPCs over SSH using the ncclient Python library
- Retrieve and filter configuration and operational data using YANG-modelled requests
- Edit device configuration via `edit-config` operations from notebook cells
- Execute notebook exercises interactively, one cell at a time

## Model-Driven Telemetry

- Receive gRPC telemetry streams pushed by the IOS-XR device at 10-second intervals
- Collect interface operational statistics via YANG-modelled sensor paths
- Store all incoming telemetry in a time-series database for historical queries
- Visualise live and historical interface traffic through a pre-built dashboard

## Traffic Generation

- Generate synthetic network traffic on demand using iperf between the Linux host and the IOS-XR device
- Observe the effect of generated traffic in real time through the telemetry dashboard

## Constraints

- An external physical or virtual IOS-XR device is mandatory; the lab does not include a simulated or containerised XR instance
- The IOS-XR device must run version 7.0.x; compatibility with other versions has not been verified
- The telemetry stack uses an unencrypted gRPC transport; no TLS is configured for the telemetry path
- iperf must be installed independently on both the Linux host and the IOS-XR device before traffic exercises can run
- The lab covers NETCONF/YANG only; RESTCONF, gNMI, and gNOI are not documented or supported

## Constraints / What it can't do
- Requires an external physical or virtual IOS-XR device (not included in the repo); lab does NOT provide a simulated XR instance
- IOS-XR version must be 7.0.x or compatible; lab was tested only against 7.0.x
- Host must be a Linux machine with a fixed IP (198.18.134.50 assumed in IOS-XR telemetry destination config)
- Python version must be 3.x; tested on 3.6.8 with ncclient 0.6.6
- Iperf must be installed on both the Linux host and the IOS-XR device to generate traffic for telemetry exercises
- docker-compose v1.23.2 required (version 3 compose file format)
