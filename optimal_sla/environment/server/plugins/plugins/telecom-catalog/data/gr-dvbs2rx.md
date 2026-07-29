# gr-dvbs2rx

**Repo:** https://github.com/igorauad/gr-dvbs2rx    **License:** GPL-3.0    **Language:** C++

## TL;DR
GNU Radio out-of-tree module with full DVB-S2 transmitter and receiver implementations for SDR. Supports RTL-SDR, USRP, PlutoSDR, and BladeRF for satellite signal reception and processing.

## What it provides
dvbs2-transmitter, dvbs2-receiver, ldpc-fec-processing, bch-fec-processing, modcod-selection, sdr-signal-processing, gnu-radio-oot-module, satellite-signal-reception, baseband-processing

## What it needs
gnu-radio-3.10+, sdr-hardware-or-emulator, cmake-build-system, libvolk, python3-runtime, c++17-compiler

## Protocols
DVB-S2 (ETSI EN 302 307) — constant coding and modulation (CCM) only; SIS and MIS input streams, MPEG Transport Stream (TS) — input to Tx, output from Rx; processing delegated to TSDuck, SigMF (Signal Metadata Format) — used by dvbs2-rec for IQ recording metadata, DVB-S2 SigMF Extension — custom metadata extension for DVB-S2 recording parameters, Multiprotocol Encapsulation (MPE) — UDP/IP over MPEG TS, supported via TSDuck tsp plugins, HTTP — monitoring server API for on-demand receiver metrics (JSON)

## Capability
gr-dvbs2rx is a GNU Radio out-of-tree module that provides a complete DVB-S2 transmitter and receiver stack for software-defined radio, implementing physical layer synchronization, LDPC/BCH forward error correction, and MPEG transport stream I/O. It ships three command-line applications — a transmitter, a receiver, and an IQ recorder — that can be piped together for loopback testing without any SDR hardware or connected to real devices for live satellite work.

## Signal Processing

- Full DVB-S2 physical layer: PL frame synchronization, symbol timing recovery, carrier frequency and phase recovery
- SIMD-accelerated LDPC decoder with hardware-accelerated SIMD support; BCH outer FEC
- BBFRAME processing and MPEG transport stream output from the receiver

## Operating Modes

- Loopback via pipe: transmitter stdout fed directly into receiver stdin, no hardware required
- File-based loopback: IQ files used as source or sink for offline testing and playback
- Live SDR reception from RTL-SDR, USRP, bladeRF, or PlutoSDR devices
- Live SDR transmission via USRP, bladeRF, or PlutoSDR
- IQ recording to SigMF-formatted capture files for later offline replay

## Fault Injection

- AWGN noise injection on the transmitter IQ output at a configurable SNR in dB
- Carrier frequency offset injection on the transmitter IQ output in Hz

## Measurement and Monitoring

- Estimated carrier frequency offset, frame lock status, average LDPC iteration count, and SNR reported at runtime
- MPEG transport stream packet counts and bitrate via TSDuck integration
- On-demand JSON metrics available from an HTTP monitoring server
- Periodic console logging of receiver metrics in JSON format

## MPEG TS Integration

- Raw transport stream accepted as transmitter input and produced as receiver output
- UDP/IP over MPEG TS (MPE) supported through TSDuck plugin pipeline
- TS layer processing, demuxing, and analysis delegated entirely to TSDuck

## Constraints

- Only CCM (constant coding and modulation) is supported; ACM and VCM are not implemented
- Only QPSK and 8PSK constellations are supported; 16APSK and 32APSK are absent
- Minimum receivable SNR is approximately 2 dB, and only when pilot symbols are enabled
- RTL-SDR is receive-only; it cannot be used for transmission
- bladeRF and PlutoSDR transmit/receive support is marked experimental
- MPEG TS processing beyond raw stream I/O is out of scope and requires external tooling
- Primarily validated against Blockstream Satellite parameters; other configurations may have reduced test coverage

## Constraints / What it can't do
- Only CCM (constant coding and modulation) is supported; ACM/VCM is not yet implemented across the full pipeline
- Only QPSK and 8PSK constellations are supported; 16APSK and 32APSK are not supported
- Minimum receivable SNR is ~2 dB and only in pilot mode; lower SNRs and pilotless operation have limited support
- RTL-SDR is Rx-only; it cannot be used as a Tx source
- bladeRF and PlutoSDR Tx/Rx support is marked experimental
- MPEG TS processing is out of scope — the project only inputs/outputs raw TS streams
- SIMD acceleration requires AVX2, SSE4.1, or NEON; falls back to scalar otherwise
- Primarily validated against Blockstream Satellite (QPSK3/5, CCM/SIS, pilots, 1 Mbaud, 0.2 roll-off, RTL-SDR TCXO)
