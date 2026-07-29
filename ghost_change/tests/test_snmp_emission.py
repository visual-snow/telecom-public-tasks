from .conftest import compose, wait_until, ws, zbx


def test_ospf_mib_answers(world):
    r = ws("snmpwalk -v2c -c public agg-lon 1.3.6.1.2.1.14.1.1")
    assert "IpAddress: 10.255.0.2" in r.stdout  # ospfRouterId


def test_frr_syslog_reaches_rsyslog(world):
    r = compose("exec", "-T", "agg-lon", "grep", "-c", "ospfd", "/var/log/frr/frr.log")
    assert int(r.stdout.strip()) > 0


def test_frr_syslog_reaches_zabbix(world):
    itemid = zbx(
        "item.get",
        {
            "host": "agg-lon",
            "filter": {"key_": "log[/var/log/frr/frr.log]"},
            "output": ["itemid"],
        },
    )[0]["itemid"]

    def ingested() -> bool:
        history = zbx("history.get", {"itemids": [itemid], "history": 2, "limit": 500})
        return any("ospfd" in h["value"] for h in history)

    wait_until(ingested, 120, "FRR syslog never reached Zabbix")


def test_linkdown_trap_reaches_snmptraps(world):
    def trap_logged() -> bool:
        log = compose(
            "exec",
            "-T",
            "zabbix-snmptraps",
            "sh",
            "-c",
            "cat /var/lib/zabbix/snmptraps/snmptraps.log",
            check=False,
        ).stdout
        return "linkDown" in log or "IF-MIB" in log

    compose("exec", "-T", "agg-lon", "ip", "link", "set", "eth1", "down")
    try:
        wait_until(trap_logged, 60, "no trap arrived", interval=3)
    finally:
        compose("exec", "-T", "agg-lon", "ip", "link", "set", "eth1", "up")
