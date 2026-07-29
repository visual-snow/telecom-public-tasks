"""Tool-level tests for the pure, docker-free part of tools.py: the per-rule counter regex
the applier/scorer parse Netfilter's forward chain with. The sandbox-backed I/O paths are
exercised live in the gold gate (run_gold_gate.py).
"""

from __future__ import annotations

from ddos_mitigation_bench import tools


def test_counter_regex_parses_committed_rule_line():
    line = (
        "\t\ttcp flags syn / syn,ack ip daddr 172.31.20.0/24 "
        'counter packets 1234 bytes 56000 drop comment "drop_syn" # handle 7'
    )
    m = tools._RULE_RE.search(line)
    assert m is not None
    packets, byte_count, comment = m.groups()
    assert int(packets) == 1234
    assert int(byte_count) == 56000
    assert comment == "drop_syn"


def test_counter_regex_ignores_uncounted_lines():
    assert (
        tools._RULE_RE.search("\t\ttype filter hook forward priority filter; policy accept;")
        is None
    )
