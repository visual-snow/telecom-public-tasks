"""ddos_flow_mitigation_sandbox: a real arm64 docker-compose sandbox over
hping3 + anteon-ddosify + ntopng + an nftables router + an nginx victim, for the
nokia-advanced-ddos-mitigation eval environment.

Two things to read, in order:
- ``config``  every infra constant, image tag, port, REST path, and world id (the
  single source of truth)
- ``stack``   the only code that touches the live containers

Every flow record, top talker, protocol breakdown, throughput figure, distinct-source
count, attack discriminator, ACL drop, and victim-availability number is MEASURED live
from a real component: ntopng computes the stats, nftables enforces and counts drops,
ddosify generates and measures the HTTP probe, hping3 emits the attack. The recipe
invents no data and re-implements no component's surface; the four worlds emerge from
native hping3/ddosify profiles. Grading is downstream, not part of this environment.
"""
