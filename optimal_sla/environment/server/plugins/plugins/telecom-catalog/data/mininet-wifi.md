# Mininet-WiFi

**Repo:** https://github.com/intrig-unicamp/mininet-wifi    **License:** unknown    **Language:** Python

## TL;DR
Software-Defined Wireless Network emulator extending Mininet with WiFi and mobility support.

## What it provides
wifi-network-emulation, sdn-wireless-controller, openflow-dataplane, mobility-simulation, 802-11-emulation, virtual-wifi-nodes, network-topology-scripting, mininet-extension

## What it needs
linux-kernel-with-mac80211-hwsim, privileged-docker-mode, x11-display-server, openvswitch, hostapd, python3-runtime

## Protocols
IEEE 802.11 (WiFi), OpenFlow (SDN control plane), WPA/WPA2 (via wpa_supplicant), IEEE 802.15.4 / 6LoWPAN (optional, via wpan tools), P4 (optional, via P4 dependencies)

## Capability
Mininet-WiFi is a Mininet fork that adds wireless station and access point emulation for software-defined networking experiments over 802.11 links. It extends the standard virtual network framework with a wireless medium simulation daemon, enabling realistic signal propagation and interference modeling while retaining full OpenFlow and OpenvSwitch compatibility. Topologies are defined programmatically via a Python API or through a graphical editor.

## Wireless Emulation

- Emulates WiFi stations and access points backed by a wireless access point daemon within a single host
- Simulates the wireless medium including signal attenuation and interference between nodes
- Supports WPA/WPA2 authentication via wireless supplicant integration
- Optionally extends to IEEE 802.15.4 and 6LoWPAN for low-power wireless scenarios

## SDN and Switching

- Integrates OpenvSwitch for OpenFlow-capable virtual switching across wireless and wired segments
- Supports P4-based data plane programming as an optional extension
- Topology control and link manipulation follow the standard Mininet CLI and API conventions

## Measurement and Observation

- Collects wireless interface statistics and link-layer metrics via standard wireless tooling
- Measures throughput and latency using external traffic generators such as iperf and ping
- Exposes per-station and per-AP association state for monitoring experiments

## Fault Injection

- Configures degraded wireless conditions (attenuation, interference) through the medium daemon
- Applies additional link impairments such as packet loss and delay via standard Linux traffic control

## Constraints

- Requires Ubuntu 16.04 or higher; certain access point daemon features are broken on earlier Ubuntu releases
- Wireless emulation depends on a kernel module not available in all virtualized or container environments; the host kernel must expose this module for any deployment mode to function
- Network Manager must be disabled on affected Ubuntu distributions to prevent interference with virtual wireless interfaces
- No built-in LTE or 5G radio access network emulation; wireless support is limited to 802.11 and optionally 802.15.4

## Constraints / What it can't do
- Requires Ubuntu 16.04 or higher; some hostapd features are broken on Ubuntu 14.04
- Docker deployment requires --privileged mode and access to host kernel wireless modules (mac80211_hwsim)
- Network Manager must be stopped on certain Ubuntu distributions to avoid interference with virtual wireless interfaces
- Wireless emulation relies on mac80211_hwsim kernel module — not available in all container or VM kernels
