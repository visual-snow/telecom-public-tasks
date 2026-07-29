# netlab

**Repo:** https://github.com/ipspace/netlab    **License:** unknown    **Language:** Python

## TL;DR
Infrastructure-as-code tool for network labs. Describe high-level network topology and routing design in YAML; netlab generates Vagrantfile, containerlab topology, Ansible inventory, IPv4/IPv6 addressing plans, and device configurations automatically.

## What it provides
multi-vendor-lab, containerlab-config-generation, yaml-driven-topology, vxlan-configuration, isis-configuration, ansible-inventory-generation, mpls-configuration, bgp-configuration, bfd-configuration, ipv4-ipv6-addressing, vagrant-topology-generation, vrrp-configuration, topology-mutation, config-mutation, network-topology-generation, network-digital-twin, jinja2-device-templates, srv6-configuration, ospf-configuration, evpn-configuration

## What it needs
containerlab, docker-runtime, ansible, python3, network-device-images, libvirt-kvm

## Protocols
OSPFv2, OSPFv3, EIGRP, IS-IS, RIPv2, RIPng, BGP, BGP-LU, L3VPN (VPNv4/VPNv6), 6PE, EVPN, SR-MPLS, SRv6, MPLS, VXLAN, VLANs, VRFs, VRRP, LLDP, BFD, LACP, LAG, MLAG, STP, DHCP, DHCPv6, IPv4, IPv6, static routes, route redistribution

## Capability
# Sandbox Capabilities

netlab is an infrastructure-as-code tool that converts declarative YAML topology descriptions into fully configured virtual networking labs. It automates addressing plans, device configuration deployment, and lab lifecycle management across VM-based and container-based runtimes. It does not include a built-in hypervisor, container engine, or network device images — these must be supplied separately.

## Topology Definition

- Labs are described in YAML, specifying nodes, links, protocols, and addressing
- IPv4 and IPv6 address plans are generated automatically from the topology
- Topology graphs can be produced for visualization in external tools
- System-wide and per-device defaults can be overridden

## Lab Lifecycle

- Labs can be started, stopped, and restarted through the CLI
- Device configurations are deployed automatically via Ansible at startup
- Configurations can be collected from running devices for inspection
- Interactive access to individual devices is supported

## Protocol Support

- IGPs: OSPF (v2/v3), IS-IS, EIGRP, RIP (v2/ng)
- BGP: base BGP, BGP-LU, L3VPN (VPNv4/VPNv6), 6PE
- Overlay and tunneling: EVPN, VXLAN, MPLS, SR-MPLS, SRv6
- Switching: VLANs, VRFs, VRRP, LACP, LAG, MLAG, STP
- Auxiliary: LLDP, BFD, DHCP, DHCPv6, static routes, route redistribution

## Observability and Reporting

- Routing reports show BGP, IS-IS, and OSPF adjacencies and prefix tables
- Packet capture is available on VM and container interfaces
- Topology graphs are generated in standard graph description formats

## Fault Injection

- Link impairment can be applied per-link: delay, packet loss, and bandwidth limiting

## Constraints

- A lab runtime must be present: either KVM with Vagrant or Docker with containerlab — neither is bundled
- Network device images (vendor OS, router firmware) are not included and must be obtained and installed independently
- Ansible is required for configuration deployment; without it, configs can be generated but not applied to devices
- Link impairment relies on Linux kernel facilities and is not functional on non-Linux hosts
- There is no real-time telemetry, SNMP collection, or web dashboard — observability is limited to CLI reports and packet captures

## Constraints / What it can't do
- requires external lab runtime: either libvirt/KVM with Vagrant or Docker with containerlab — netlab does not include a built-in hypervisor or container engine
- network device images (VM or container) must be separately obtained and installed; netlab does not provide or bundle device images
- Ansible is required for device configuration deployment; without it, configuration generation is possible but not deployment
- devcontainer Dockerfile is based on Python 3.11 on Debian Bookworm — other base OS combinations are not officially provided
- link impairment (netlab tc) relies on Linux kernel netem, so it is only functional on Linux hosts or Linux-based container environments
