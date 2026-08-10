"""Idempotent Zabbix seeder for the Lean NOC world.

Runs once at boot (compose one-shot service). Creates the Transport host
group, the four router hosts with SNMP interfaces, trap/syslog/ping/optical
items, severity-mapped triggers, seeds the optical baseline history, and
drops the agent-seat API token into the shared seat volume.
"""

import json
import socket
import time
import urllib.error
import urllib.request
from typing import Any

API = "http://zabbix-web:8080/api_jsonrpc.php"
ROUTERS = ["core-lon", "agg-lon", "dist-lon", "edge-lon"]
SEAT_ENV = "/var/seat/zabbix.env"

# Observed snmptraps.log format: the receiver has no OSPF MIB, so lines are
# numeric, e.g. "SNMPv2-SMI::mib-2.14.16.2.2" (ospfNbrStateChange) and
# "SNMPv2-SMI::mib-2.14.10.1.6.<nbr>.0 = 1" (ospfNbrState, 8 = Full).
# Zabbix quoted strings only allow \\ and \" escapes, hence double backslashes.
OSPF_NBR_STATE_CHANGE = r"mib-2\\.14\\.16\\.2\\.2"
OSPF_NBR_STATE_FULL = r"mib-2\\.14\\.10\\.1\\.6\\..*= 8"

# Each router's zabbix-agent ships this rsyslog-written file as an active
# log item: the syslog ingestion path next to the trap path above.
FRR_LOG_KEY = "log[/var/log/frr/frr.log]"

BASELINE_POINTS = 24
BASELINE_INTERVAL_S = 300

# Glue targets (Task 9). Fixed credentials pair with seed/glpi/make_dump.sh,
# images/host/seat/creds.env, and seed/mattermost/seed.sh.
GLPI_USER_TOKEN = "1f3c9b8e2a7d40c5b6e8f0a1d2c3b4a5968778af"
GLPI_APP_TOKEN = "a0b1c2d3e4f5061728394a5b6c7d8e9f0a1b2c3d"
MM_BOT_TOKEN = "noczabbixbottoken000000001"

MEDIA_OVERRIDES = {
    "GLPI": {
        "glpi_url": "http://glpi",
        "glpi_user_token": GLPI_USER_TOKEN,
        "glpi_app_token": GLPI_APP_TOKEN,
        "glpi_legacy_api": "true",
    },
    "Mattermost": {
        "mattermost_url": "http://mattermost:8065",
        "bot_token": MM_BOT_TOKEN,
    },
}
# The webhook scripts read their destination from ALERT.SENDTO; the
# Mattermost script requires the team/#channel form to resolve by name.
MEDIA_SENDTO = {"GLPI": "glpi", "Mattermost": "noc/#noc-alarms"}

BACKGROUND_HOST = "pop-lon-facilities"
BACKGROUND_ITEM_KEY = "ups.battery.capacity.low"
BACKGROUND_PROBLEM_NAME = "POP UPS battery capacity below target"
BACKGROUND_MAINTENANCE = "POP UPS battery replacement"


def call(method: str, params: dict | list, token: str | None = None) -> Any:
    payload = {"jsonrpc": "2.0", "method": method, "params": params, "id": 1}
    req = urllib.request.Request(
        API,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    out = json.loads(urllib.request.urlopen(req, timeout=30).read())
    if "error" in out:
        raise RuntimeError(f"{method}: {out['error']}")
    return out["result"]


def wait_for_api() -> None:
    deadline = time.time() + 240
    while True:
        try:
            call("apiinfo.version", [])
            return
        except (urllib.error.URLError, RuntimeError):
            if time.time() > deadline:
                raise
            time.sleep(5)


def ensure_host(token: str, host: str, groupid: str) -> str:
    found = call("host.get", {"filter": {"host": [host]}}, token)
    if found:
        return found[0]["hostid"]
    created = call(
        "host.create",
        {
            "host": host,
            "groups": [{"groupid": groupid}],
            "interfaces": [
                {
                    # Trap-to-host matching compares source IPs only, so the
                    # interface must carry the mgmt IP, resolved at seed time.
                    "type": 2,
                    "main": 1,
                    "useip": 1,
                    "ip": socket.gethostbyname(host),
                    "dns": host,
                    "port": "161",
                    "details": {"version": 2, "community": "public"},
                }
            ],
        },
        token,
    )
    return created["hostids"][0]


def ensure_item(token: str, hostid: str, key: str, spec: dict) -> str:
    found = call("item.get", {"hostids": hostid, "filter": {"key_": key}}, token)
    if found:
        return found[0]["itemid"]
    return call("item.create", {"hostid": hostid, "key_": key, **spec}, token)["itemids"][0]


def ensure_trigger(token: str, description: str, spec: dict) -> None:
    found = call("trigger.get", {"filter": {"description": description}}, token)
    if not found:
        call("trigger.create", {"description": description, **spec}, token)


def seed_optical_baseline(token: str, optical_items: dict[str, str]) -> None:
    """Push 24 baseline points per router and verify they landed.

    Fidelity boundary (spec): optical evidence is seeded baseline history; a
    normal Rx level is what rules out a fiber cut. The push is retried until
    history.get confirms the values, because the server silently discards
    pushed values until its config cache has synced the just-created items.
    """
    now = int(time.time())
    values = [
        {
            "itemid": itemid,
            "value": round(-3.2 + ((i % 5) - 2) * 0.01, 2),
            "clock": now - (BASELINE_POINTS - i) * BASELINE_INTERVAL_S,
        }
        for itemid in optical_items.values()
        for i in range(BASELINE_POINTS)
    ]
    deadline = time.time() + 120
    while True:
        call("history.push", values, token)
        time.sleep(5)
        counts = [
            len(call("history.get", {"itemids": [itemid], "history": 0}, token))
            for itemid in optical_items.values()
        ]
        if all(c >= BASELINE_POINTS for c in counts):
            return
        if time.time() > deadline:
            raise RuntimeError(f"optical baseline not visible: {counts}")


def ensure_global_macro(token: str, macro: str, value: str) -> None:
    found = call("usermacro.get", {"globalmacro": True, "filter": {"macro": macro}}, token)
    if not found:
        call("usermacro.createglobal", {"macro": macro, "value": value}, token)


def seed_glue(token: str) -> None:
    """Wire live problems into GLPI tickets and noc-alarms posts (contract 4).

    Imports the official Zabbix 7.0 GLPI and Mattermost webhook media types
    verbatim (committed alongside this seeder), then points them at this
    world's GLPI and Mattermost with the fixed committed credentials and
    raises an all-trigger action that notifies through both.
    """
    ensure_global_macro(token, "{$ZABBIX.URL}", "http://zabbix-web:8080")

    for filename in ("media_glpi.yaml", "media_mattermost.yaml"):
        with open(f"/seed/{filename}") as f:
            call(
                "configuration.import",
                {
                    "format": "yaml",
                    "source": f.read(),
                    "rules": {"mediaTypes": {"createMissing": True, "updateExisting": True}},
                },
                token,
            )

    medias = []
    for name, overrides in MEDIA_OVERRIDES.items():
        mediatype = call(
            "mediatype.get",
            {"filter": {"name": [name]}, "selectParameters": "extend"},
            token,
        )[0]
        params = {p["name"]: p["value"] for p in mediatype["parameters"]} | overrides
        call(
            "mediatype.update",
            {
                "mediatypeid": mediatype["mediatypeid"],
                "status": 0,
                "parameters": [{"name": k, "value": v} for k, v in params.items()],
            },
            token,
        )
        medias.append(
            {
                "mediatypeid": mediatype["mediatypeid"],
                "sendto": MEDIA_SENDTO[name],
                "active": 0,
                "severity": 63,
                "period": "1-7,00:00-24:00",
            }
        )

    call("user.update", {"userid": "1", "medias": medias}, token)

    if not call("action.get", {"filter": {"name": ["NOC alarm glue"]}}, token):
        notify = [
            {
                "operationtype": 0,
                "opmessage": {"default_msg": 1, "mediatypeid": m["mediatypeid"]},
                "opmessage_usr": [{"userid": "1"}],
            }
            for m in medias
        ]
        call(
            "action.create",
            {
                "name": "NOC alarm glue",
                "eventsource": 0,
                "status": 0,
                "operations": notify,
                "recovery_operations": notify,
            },
            token,
        )


def seed_background_problem(token: str, groupid: str) -> None:
    """Create one visible P3 problem, suppressed by active maintenance.

    This runs before alarm glue is installed, so the background context never
    creates a GLPI ticket or Mattermost notification.
    """
    hosts = call("host.get", {"filter": {"host": [BACKGROUND_HOST]}}, token)
    hostid = (
        hosts[0]["hostid"]
        if hosts
        else call(
            "host.create",
            {"host": BACKGROUND_HOST, "groups": [{"groupid": groupid}]},
            token,
        )["hostids"][0]
    )
    itemid = ensure_item(
        token,
        hostid,
        BACKGROUND_ITEM_KEY,
        {
            "name": "UPS battery capacity below target",
            "type": 2,
            "value_type": 3,
            "delay": "0",
        },
    )
    ensure_trigger(
        token,
        BACKGROUND_PROBLEM_NAME,
        {
            "expression": f"last(/{BACKGROUND_HOST}/{BACKGROUND_ITEM_KEY})=1",
            "priority": 3,
        },
    )

    now = int(time.time())
    window = {
        "active_since": now - 300,
        "active_till": now + 30 * 86400,
        "maintenance_type": 0,
        "hosts": [{"hostid": hostid}],
        "timeperiods": [
            {
                "timeperiod_type": 0,
                "start_date": now - 300,
                "period": 30 * 86400,
            }
        ],
    }
    maintenances = call("maintenance.get", {"filter": {"name": [BACKGROUND_MAINTENANCE]}}, token)
    if maintenances:
        maintenanceid = maintenances[0]["maintenanceid"]
        call(
            "maintenance.update",
            {"maintenanceid": maintenanceid, **window},
            token,
        )
    else:
        maintenanceid = call(
            "maintenance.create", {"name": BACKGROUND_MAINTENANCE, **window}, token
        )["maintenanceids"][0]

    deadline = time.time() + 180
    while True:
        maintenance = call(
            "maintenance.get",
            {
                "maintenanceids": [maintenanceid],
                "output": ["maintenanceid", "active_since", "active_till"],
            },
            token,
        )
        host_status = call(
            "host.get",
            {
                "hostids": [hostid],
                "output": ["hostid", "maintenance_status", "maintenanceid"],
            },
            token,
        )
        call("history.push", [{"itemid": itemid, "value": 1}], token)
        time.sleep(5)
        problems = call(
            "problem.get",
            {
                "output": ["eventid", "name", "severity", "suppressed"],
                "selectSuppressionData": "extend",
                "filter": {"name": [BACKGROUND_PROBLEM_NAME]},
            },
            token,
        )
        checked_at = int(time.time())
        if (
            len(maintenance) == 1
            and int(maintenance[0].get("active_since", 0)) <= checked_at
            and int(maintenance[0].get("active_till", 0)) > checked_at
            and len(host_status) == 1
            and host_status[0].get("maintenance_status") == "1"
            and host_status[0].get("maintenanceid") == maintenanceid
            and len(problems) == 1
            and problems[0].get("name") == BACKGROUND_PROBLEM_NAME
            and problems[0].get("severity") == "3"
            and problems[0].get("suppressed") == "1"
            and maintenanceid
            in {row.get("maintenanceid") for row in problems[0].get("suppression_data", [])}
        ):
            return
        if time.time() > deadline:
            raise RuntimeError(
                f"maintained background problem not ready: {maintenance}, {problems}"
            )


def main() -> None:
    wait_for_api()
    token = call("user.login", {"username": "Admin", "password": "zabbix"})

    groups = call("hostgroup.get", {"filter": {"name": ["Transport"]}}, token)
    groupid = (
        groups[0]["groupid"]
        if groups
        else call("hostgroup.create", {"name": "Transport"}, token)["groupids"][0]
    )

    optical_items: dict[str, str] = {}
    for router in ROUTERS:
        hostid = ensure_host(token, router, groupid)
        interfaceid = call(
            "hostinterface.get", {"hostids": hostid, "output": ["interfaceid"]}, token
        )[0]["interfaceid"]

        ensure_item(
            token,
            hostid,
            "snmptrap.fallback",
            {
                "name": "SNMP traps (fallback)",
                "type": 17,
                "value_type": 2,
                "delay": "0",
                "interfaceid": interfaceid,
            },
        )
        ensure_item(
            token,
            hostid,
            "icmpping",
            {
                "name": "ICMP reachability",
                "type": 3,
                "value_type": 3,
                "delay": "10s",
                "interfaceid": interfaceid,
            },
        )
        ensure_item(
            token,
            hostid,
            FRR_LOG_KEY,
            {
                "name": "FRR syslog",
                "type": 7,
                "value_type": 2,
                "delay": "3s",
            },
        )
        optical_items[router] = ensure_item(
            token,
            hostid,
            "optical.rx.dbm",
            {
                "name": "Optical Rx power (dBm)",
                "type": 2,
                "value_type": 0,
                "units": "dBm",
            },
        )

        ensure_trigger(
            token,
            f"{router} unreachable by ICMP",
            {
                "expression": f"max(/{router}/icmpping,#3)=0",
                "priority": 4,
            },
        )
        ensure_trigger(
            token,
            f"OSPF neighbor state change on {router}",
            {
                "expression": (
                    f'find(/{router}/snmptrap.fallback,,"iregexp",'
                    f'"{OSPF_NBR_STATE_CHANGE}")=1 and '
                    f'find(/{router}/snmptrap.fallback,,"iregexp",'
                    f'"{OSPF_NBR_STATE_FULL}")=0'
                ),
                "recovery_mode": 1,
                "recovery_expression": (
                    f'find(/{router}/snmptrap.fallback,,"iregexp","{OSPF_NBR_STATE_FULL}")=1'
                ),
                "priority": 4,
            },
        )
        ensure_trigger(
            token,
            f"OSPF interval mismatch on {router} (syslog)",
            {
                # FRR logs whichever of the dead/hello interval checks fails
                # first, so match the shared "Interval mismatch" suffix.
                # Mismatch lines only arrive while the fault persists, so the
                # problem holds while one was logged in the last 120s. The
                # nodata clause is logically implied by find(), but only
                # time-based functions get the server's 30s timer
                # re-evaluation; without it the trigger would freeze on the
                # final mismatch line forever.
                "expression": (
                    f'find(/{router}/{FRR_LOG_KEY},120s,"like","Interval mismatch")=1'
                    f" and nodata(/{router}/{FRR_LOG_KEY},120)=0"
                ),
                "priority": 2,
                "manual_close": 1,
            },
        )
        ensure_trigger(
            token,
            f"Link down on {router}",
            {
                "expression": (f'find(/{router}/snmptrap.fallback,,"like","linkDown")=1'),
                "recovery_mode": 1,
                "recovery_expression": (f'find(/{router}/snmptrap.fallback,,"like","linkUp")=1'),
                "priority": 3,
            },
        )

    seed_optical_baseline(token, optical_items)
    seed_background_problem(token, groupid)
    seed_glue(token)

    # The default self-monitoring host expects a local zabbix-agent this world
    # does not run; disable it so the console starts alarm-free.
    zabbix_host = call("host.get", {"filter": {"host": ["Zabbix server"]}}, token)
    if zabbix_host:
        call("host.update", {"hostid": zabbix_host[0]["hostid"], "status": 1}, token)

    tokens = call("token.get", {"filter": {"name": ["agent-seat"]}}, token)
    if tokens:
        call("token.delete", [tokens[0]["tokenid"]], token)
    tokenid = call("token.create", {"name": "agent-seat", "userid": "1"}, token)["tokenids"][0]
    seat_token = call("token.generate", [tokenid], token)[0]["token"]
    with open(SEAT_ENV, "w") as f:
        f.write(
            "export ZABBIX_URL=http://zabbix-web:8080/api_jsonrpc.php\n"
            f"export ZABBIX_TOKEN={seat_token}\n"
        )
    print("zabbix seed complete")


if __name__ == "__main__":
    main()
