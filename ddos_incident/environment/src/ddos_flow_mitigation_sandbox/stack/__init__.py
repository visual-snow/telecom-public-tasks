"""The live-stack boundary: every function here acts on a real running container.

If a function reads from ntopng REST, enforces or counts an nftables rule, runs a
ddosify probe, or starts an hping3 attack, it lives in this package and nowhere else.
There is no pure/disk counterpart: the worlds are native traffic profiles produced by
the real generators, so nothing is seeded or simulated.

Read the modules in this order:
- ``compose``  the one place we shell out (docker compose exec)
- ``ops``      raw reads/writes against ntopng REST, nftables, ddosify, and hping3
- ``worlds``   apply a native profile, measure live, freeze the W0 baseline
- ``tools``    the seven agent primitives: read live, return raw evidence
"""
