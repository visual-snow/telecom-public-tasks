# MaxiNet

**Repo:** https://github.com/maxinet/maxinet    **License:** unknown    **Language:** Python

## TL;DR
Extends Mininet to span network emulation across multiple physical machines using GRE tunnels for very large SDN network emulation.

## What it provides
distributed-network-emulation, sdn-topology-emulation, openflow-control-plane, large-scale-network-topology, gre-tunnel-interconnect, mininet-extension, docker-host-emulation

## What it needs
multiple-physical-machines, mininet-installed, openvswitch, python2-runtime, ssh-cluster-access, containernet-optional

## Protocols
Pyro4 RPC — control plane between FrontendServer and WorkerServers (nameserver port 9090), GRE tunnels — default inter-worker data-plane tunnels linking switch ports across machines, STT (Stateless Transport Tunneling) — optional alternative to GRE via OpenVSwitch (useSTT=True), OpenFlow — southbound SDN control protocol between OVSSwitch/UserSwitch and an external controller (default port 6633), SSH — file transfer and X11 forwarding between frontend and workers (port 5345)

## Capability
MaxiNet is a distributed SDN network emulator that extends Mininet across multiple physical machines, enabling large-scale topology experiments that exceed the capacity of a single host. A central coordinator partitions the topology graph using METIS and distributes subtopologies to worker nodes connected over inter-machine tunnels. An external OpenFlow controller drives the emulated switches via the standard SDN southbound interface.

## Topology & Partitioning
- Automatic METIS-based partitioning splits a single topology into per-worker subgraphs weighted by a configurable share value
- Static mapping mode lets experiments assign nodes to specific workers explicitly
- Dynamic topology modification allows adding hosts, switches, and tunnels while an experiment is running
- Link fault injection brings individual emulated links up or down at runtime

## Network Emulation
- GRE tunnels carry inter-worker data-plane traffic by default; STT tunneling is available as an alternative
- OpenFlow southbound protocol connects emulated switches to an external controller
- Host network interfaces support TCP Segmentation Offload deactivation and RSS load-balancing across multiple worker IPs
- Link bandwidth limiting and other traffic-control parameters are applied per emulated interface

## Node Modes
- Default mode uses standard Mininet hosts and Open vSwitch switches
- Optional Docker-container node mode replaces hosts with containers via the ContainerNet fork
- Optional libvirt node mode replaces hosts with hypervisor-managed virtual machines

## Measurement & Monitoring
- Per-worker CPU, memory, and network-interface utilisation logging activated through a single monitor call
- Post-experiment plotting of monitored resource data from collected logs
- Bandwidth measurement between emulated hosts via iperf
- Reachability and latency checks via ping and ICMP RTT

## Configuration
- Single INI-format configuration file shared across all nodes covers the coordinator, each worker, and shared secrets
- HMAC password authenticates remote procedure calls traffic between the coordinator and workers
- Threadpool size on the coordinator governs maximum cluster scale (each worker consumes dedicated threads)

## Constraints
- Requires Python 2; the codebase is incompatible with Python 3
- Installer and dependencies are validated only on Debian 8 and Ubuntu 14.04; other distributions are unsupported
- STT tunneling does not support bandwidth limiting or other traffic-control link parameters
- Physical network MTU must exceed 1500 bytes to carry GRE-encapsulated packets without MTU reduction
- No multi-tenancy isolation — the cluster must run on a trusted private network
- METIS must be installed separately; topology partitioning fails without it
- No built-in REST or gRPC management API; control is exclusively through the Python API or interactive CLI

## Constraints / What it can't do
- Requires Python 2 (python2) — codebase uses Python 2 syntax throughout; incompatible with Python 3
- Supported OS is Debian 8 or Ubuntu 14.04 — installer and dependencies are tested only on these versions
- STT tunnels do not support bandwidth limiting or other TC-based link parameters
- Physical network MTU must be > 1500 bytes to carry GRE-encapsulated 1500-byte packets; otherwise runWith1500MTU must be set True (reduces effective MTU)
- MaxiNet provides no multi-tenancy isolation — any cluster can interact with any worker; must run on a trusted private network
- Each worker requires 2 threads on the FrontendServer; default threadpool of 256 limits cluster to ~128 workers
- METIS must be installed separately (not a pip dependency); topology partitioning fails without it
