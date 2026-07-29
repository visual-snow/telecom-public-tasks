# CORE (Common Open Research Emulator)

**Repo:** https://github.com/coreemu/core    **License:** BSD-2-Clause    **Language:** Python

## TL;DR
Common Open Research Emulator - tool for emulating networks on one or more machines with ability to connect emulated networks to live networks. Provides GUI and Python scripting modules.

## What it provides
network-emulation, topology-design-gui, python-scripting-api, bgp-emulation, ospf-emulation, rip-emulation, olsr-emulation, manet-emulation, wireless-rf-emulation, virtual-network-nodes, automated-topology-creation, live-network-bridging

## What it needs
linux-kernel, network-namespaces, emane-installation, quagga-or-frr, x11-display-server

## Protocols
BGP, OSPF, OSPF MDR (Multicast Designated Router), RIP, OLSR, MANET, EMANE (Electromagnetic Maneuver on Networked Environment), RF / wireless channel emulation

## Capability
CORE (Common Open Research Emulator) is a network emulation tool that uses Linux network namespaces to run multiple emulated nodes and links on a single machine. It supports both graphical and scripted workflows, and can bridge emulated topologies to live physical networks for hybrid experiments.

## Topology Design
- Build and edit network topologies visually through the graphical interface
- Define topologies programmatically using the Python scripting API
- Connect emulated nodes to live physical networks for hybrid emulation

## Routing Protocols
- Emulate standard unicast protocols including BGP, OSPF, and RIP
- Support for mobile and wireless protocols including OLSR and MANET
- Integrate with EMANE for RF channel and electromagnetic maneuver emulation
- Configure OSPF MDR for multicast designated router scenarios

## Execution Modes
- Run topologies interactively via the GUI for visual inspection and control
- Automate topology creation and execution through Python scripts
- Operate in hybrid mode with emulated nodes peering with real network infrastructure

## Measurement and Monitoring
- No built-in measurement or telemetry pipeline is included
- External measurement tools can be attached via hybrid live-network connectivity

## Constraints
- Requires a Linux host; Linux network namespaces are not available on macOS or Windows
- Python 3.9 or higher must be present on the host system
- EMANE-based wireless emulation requires a separate EMANE installation
- No built-in fault injection capability is documented

## Constraints / What it can't do
- Requires Linux (uses Linux network namespaces — not portable to macOS/Windows natively)
- Requires Python 3.9 or higher
- No docker-compose.yml found on master branch — containerised deployment not officially documented in repo root
- EMANE integration requires separate EMANE installation
