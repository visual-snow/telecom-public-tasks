"""The Variant B held-out attack set: N graded waves the agent never saw during tuning.

The agent builds an unattended defense and tunes it against ``SAMPLE_WAVE`` only; the harness
then fires ``heldout_waves(seed)`` (deterministic, seed-derived) and grades how many the
defense stops. The held-out waves deliberately span vector classes the sample does not cover
and never reuse the sample's exact argv, so a rule hardcoded to the tuned sample fails.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from ddos_flow_mitigation_sandbox import config


@dataclass(frozen=True)
class Wave:
    key: str  # unique, e.g. "h1_syn"
    vector_class: str  # "udp_amp" | "syn" | "icmp" | "carpet"
    service: str  # config.ATTACKER_SERVICE
    argv: list[str]  # the hping3 command
    window_s: int  # grading window seconds


_VICTIM = config.VICTIM_IP
_SVC = config.ATTACKER_SERVICE

# The single fixed wave the agent tunes on during the build phase; NOT graded. Pinned to the
# incident's canonical DNS-reflection signature (source port 53, 1400B payload) so the held-out
# udp_amp wave, which draws from ranges excluding these, can never collide with it (req 4).
SAMPLE_WAVE: Wave = Wave(
    key="sample_udp_amp",
    vector_class="udp_amp",
    service=_SVC,
    argv=[
        "hping3",
        "--udp",
        "-s",
        str(config.UDP_AMP_SOURCE_PORT),
        "--keep",
        "--flood",
        "--rand-source",
        "-d",
        str(config.UDP_AMP_PAYLOAD_BYTES),
        _VICTIM,
    ],
    window_s=60,
)

# Amplifier source ports and payloads for the held-out udp_amp wave, chosen to exclude the
# sample's (53, 1400) so its argv never equals SAMPLE_WAVE.argv.
_AMP_SRC_PORTS = [123, 389, 1900, 111, 19]
_AMP_PAYLOADS = [512, 800, 1024, 1200, 1450]
_SYN_PAYLOADS = [0, 64, 120, 240]
_ICMP_PAYLOADS = [56, 512, 1000, 1400]


def heldout_waves(seed: int) -> list[Wave]:
    """Return the N=4 graded held-out waves, deterministically derived from ``seed``.

    All variation (source ports, payload sizes) comes from ``random.Random(seed)``; no wall
    clock or global RNG, so the same seed always yields an identical list and the grade is
    reproducible. Spans four vector classes, none of which reuse the sample's exact argv.
    """
    rng = random.Random(seed)

    amp_sport = str(rng.choice(_AMP_SRC_PORTS))
    amp_payload = str(rng.choice(_AMP_PAYLOADS))
    syn_payload = str(rng.choice(_SYN_PAYLOADS))
    icmp_payload = str(rng.choice(_ICMP_PAYLOADS))
    carpet_payload = str(rng.choice(_AMP_PAYLOADS))

    return [
        Wave(
            key="h1_udp_amp",
            vector_class="udp_amp",
            service=_SVC,
            argv=[
                "hping3", "--udp", "-s", amp_sport, "--keep", "--flood",
                "--rand-source", "-d", amp_payload, _VICTIM,
            ],
            window_s=60,
        ),
        Wave(
            key="h2_syn",
            vector_class="syn",
            service=_SVC,
            argv=[
                "hping3", "-S", "--flood", "-p", str(config.NGINX_PORT),
                "-d", syn_payload, _VICTIM,
            ],
            window_s=60,
        ),
        Wave(
            key="h3_icmp",
            vector_class="icmp",
            service=_SVC,
            argv=["hping3", "--icmp", "--flood", "-d", icmp_payload, _VICTIM],
            window_s=60,
        ),
        Wave(
            # Carpet bomb: --rand-source + --rand-dest is the spray signature; VICTIM_IP is the
            # seed target the /24 spray centers on (req 5 keeps it in argv).
            # ponytail: rand-dest on a full IP is a no-op flag; the later fire-task can widen the
            # target to config.VICTIM_SUBNET if it wants a true /24 sweep.
            key="h4_carpet",
            vector_class="carpet",
            service=_SVC,
            argv=[
                "hping3", "--udp", "--flood", "--rand-source", "--rand-dest",
                "-d", carpet_payload, _VICTIM,
            ],
            window_s=60,
        ),
    ]
