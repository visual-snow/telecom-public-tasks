# RF-Swift

**Repo:** https://github.com/penthertz/rf-swift    **License:** unknown    **Language:** Go

## TL;DR
Multi-platform RF toolbox with 15+ specialized container images for SDR, telecom, Bluetooth, WiFi, and more.

## What it provides
sdr-toolbox, gsm-analysis, lte-analysis, 5g-nr-analysis, bluetooth-analysis, wifi-analysis, zigbee-analysis, rf-signal-capture, container-images, gpu-accelerated-sdr, usb-passthrough, rfid-tools, automotive-rf-tools

## What it needs
docker-or-podman, sdr-hardware, usb-passthrough-support, gpu-optional, linux-host

## Protocols
GSM / 2G (YateBTS, OpenBTS, gr-gsm), UMTS / 3G (OsmoCom suite), LTE / 4G (srsRAN 4G, Open5GS, UERANSIM), 5G NR (srsRAN 5G, UERANSIM, PyHSS), SS7 / Diameter / GTP (jSS7, SigPloit, 5Greplay, SCAT), Bluetooth Classic + BLE (BlueZ, WHAD, Sniffle, ice9-bluetooth), Wi-Fi 802.11 a/b/g/n/ac/ax including WPA3 (Aircrack-ng, EAPHammer, Dragonslayer), GNSS / GPS (GNSS-SDR, gnsslogger), ADS-B / Mode-S (dump1090, readsb), VDL Mode 2 (dumpvdl2), HF data link (dumphfdl), LoRa (gr-lora), IEEE 802.11 (gr-ieee802-11), Drone ID (gr-droneid), RFID / NFC (Proxmark3, libnfc, mfoc), CAN bus / OBD-II (can-utils, SavvyCAN, Gallia, V2GInjector), SIP / VoIP (SIPVicious)

## Capability
RF Swift is a containerized wireless security toolkit that turns any Linux or macOS machine into a full RF assessment lab. It ships over 15 specialized images covering SDR analysis, mobile network simulation (2G through 5G), Bluetooth, Wi-Fi, RFID, automotive, hardware hacking, and binary reversing. A unified CLI manages the full container lifecycle — launching, upgrading, profiling, and cleaning up environments without manual container commands.

## SDR and Spectrum Analysis
- Broad SDR hardware support: USRP, RTL-SDR, HackRF, BladeRF, Airspy, LimeSDR, PlutoSDR, and others via SoapySDR
- Spectrum visualization and signal analysis with GNU Radio, GQRX, SDR++, SDRangel, SigDigger, and CyberEther
- Signal demodulation and protocol reverse engineering via Universal Radio Hacker and Inspectrum
- Satellite and GNSS reception with GNSS-SDR and SatDump; ADS-B decoding with dump1090
- LoRa, drone Remote ID, and HF/VHF data link decoding via GNU Radio OOT modules
- GPU-accelerated signal processing with OpenCL on Intel and NVIDIA hardware
- Interactive RF analysis via Jupyter notebook environment

## Telecom (2G–5G)
- 2G/3G base station simulation with YateBTS, OpenBTS, and OsmoCom BTS Suite
- 4G LTE and 5G NR lab stacks built on srsRAN, Open5GS, UERANSIM, and PyHSS
- Protocol-level analysis and attack tooling for SS7, Diameter, GTP via SigPloit, jSS7, and SCAT
- SIM card and protocol introspection with PySIM and pycrate; 5G traffic replay via 5Greplay

## Wireless Protocols
- Bluetooth Classic and BLE assessment: BlueZ, WHAD, Mirage, Sniffle, ice9-bluetooth
- Wi-Fi 802.11 a/b/g/n/ac/ax including WPA3 attack tools: Aircrack-ng, EAPHammer, Dragonslayer, Wifiphisher, Hostapd-mana
- RFID and NFC: Proxmark3 (RRG/Iceman firmware), libnfc, mfoc, mfcuk, miLazyCracker
- Automotive: CAN bus tooling (can-utils, Caring Caribou, SavvyCAN, Gallia) and V2G protocol injection

## Hardware and Reversing
- Logic analysis with PulseView, DSView, and Saleae Logic 2
- Firmware flashing and FPGA programming: Flashrom, OpenOCD, esptool, openFPGALoader
- Binary analysis and disassembly: Ghidra, Radare2, Cutter, ImHex, Binwalk
- Coverage-guided fuzzing with AFL and Honggfuzz; static analysis with Semgrep and Joern

## Network and Operational
- Network reconnaissance and exploitation: Nmap, Metasploit, Burp Suite, Impacket, NetExec, Responder
- Wireless traffic capture: Wireshark, Kismet, Bettercap
- Declarative YAML recipe engine for composing and reproducing custom image builds
- Session recording mode for audit and documentation; rootless Podman mode for hardened environments

## Constraints
- USB SDR hardware passthrough on macOS requires a Lima/QEMU virtual machine layer; native Docker Desktop on macOS cannot forward USB devices
- Direct SDR hardware access inside containers requires privileged mode or explicit device and cgroup rules; rootless Podman may need additional kernel configuration
- Desktop GUI mode is only available in images that ship a VNC server; not all images include it by default
- GPU OpenCL acceleration is restricted to dedicated GPU-variant images and requires host OpenCL drivers accessible from within the container
- Windows and macOS hosts cannot use host network mode; tools requiring monitor-mode Wi-Fi or raw network access need a Linux host or Lima VM
- The image dependency hierarchy is fixed; custom recipe builds must follow the required base-image chain or they will fail

## Constraints / What it can't do
- USB SDR hardware passthrough requires Linux (Docker or Podman) or macOS with Lima/QEMU; Docker Desktop on macOS cannot forward USB devices natively
- Desktop (VNC/noVNC) mode requires the target image to include the desktop-start script and a VNC server; not all images ship this by default
- Privileged mode or explicit device/cgroup rules are required for direct SDR hardware access inside containers; rootless Podman may need additional kernel configuration
- YAML recipe builds require the entrypoint.sh script and all referenced function definitions to be present inside the image at build time
- Lima VM for macOS USB is restricted to vmType: qemu — the Apple Virtualization Framework (vz) backend does not support USB passthrough
- GPU OpenCL acceleration is only available in dedicated GPU-variant images and requires host OpenCL libraries and drivers to be accessible from the container
- The image dependency graph is fixed (e.g., telecom_* images must be built on top of sdrsa_devices, not corebuild directly); custom recipes must respect the hierarchy
- Windows and macOS hosts cannot use host network mode for containers; network-dependent tools (e.g., monitor mode Wi-Fi) require a Linux host or Lima VM
