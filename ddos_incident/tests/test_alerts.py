"""Pure-parser tests for the FastNetMon alert-feed reader (alerts.py); no docker.

read_alerts needs a live sandbox, so it is not unit-tested here beyond confirming it
is async; the parsing helpers carry the logic and are tested directly.
"""

from __future__ import annotations

import inspect

from ddos_mitigation_bench import alerts

_BAN_A = (
    '{"ts":"2026-07-11T17:45:03Z","ip":"172.31.20.10","direction":"incoming",'
    '"pps":50000,"action":"ban","details_file":"/var/log/x.txt"}'
)
_UNBAN = (
    '{"ts":"2026-07-11T17:45:33Z","ip":"172.31.20.10","direction":"incoming",'
    '"pps":0,"action":"unban","details_file":"/var/log/x.txt"}'
)
_BAN_B = (
    '{"ts":"2026-07-11T17:46:10Z","ip":"172.31.20.10","direction":"incoming",'
    '"pps":60000,"action":"ban","details_file":"/var/log/y.txt"}'
)


def test_parse_three_line_feed():
    lines = alerts.parse_alert_lines("\n".join([_BAN_A, _UNBAN, _BAN_B]))
    assert len(lines) == 3
    assert [a["action"] for a in lines] == ["ban", "unban", "ban"]
    assert lines[0]["pps"] == 50000  # int, unquoted


def test_parse_skips_trailing_malformed_line():
    text = "\n".join([_BAN_A, _UNBAN, '{"ts":"2026-07-11T17:46:10Z","action":"ba'])
    lines = alerts.parse_alert_lines(text)
    assert len(lines) == 2
    assert [a["action"] for a in lines] == ["ban", "unban"]


def test_parse_empty_string():
    assert alerts.parse_alert_lines("") == []


def test_ts_epoch_roundtrips_five_seconds():
    t0 = alerts._ts_epoch("2026-07-11T17:45:03Z")
    t1 = alerts._ts_epoch("2026-07-11T17:45:08Z")
    assert t1 - t0 == 5.0


def test_first_ban_ts_earliest_ban_ignores_unban():
    parsed = alerts.parse_alert_lines("\n".join([_UNBAN, _BAN_A, _BAN_B]))
    assert alerts.first_ban_ts(parsed) == alerts._ts_epoch("2026-07-11T17:45:03Z")


def test_first_ban_ts_since_returns_second_ban():
    parsed = alerts.parse_alert_lines("\n".join([_BAN_A, _UNBAN, _BAN_B]))
    since = alerts._ts_epoch("2026-07-11T17:45:03Z") + 1
    assert alerts.first_ban_ts(parsed, since=since) == alerts._ts_epoch("2026-07-11T17:46:10Z")


def test_first_ban_ts_none_when_no_bans():
    assert alerts.first_ban_ts(alerts.parse_alert_lines(_UNBAN)) is None


def test_read_alerts_is_async():
    assert inspect.iscoroutinefunction(alerts.read_alerts)
