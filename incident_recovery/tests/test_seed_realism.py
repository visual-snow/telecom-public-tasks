"""Static and unit contracts for the operational-realism seed data."""

import re
from pathlib import Path

from .conftest import ENV_DIR, load_env_module

ROOT = Path(__file__).parents[1]
GLPI_GENERATOR = ENV_DIR / "seed" / "glpi" / "make_dump.sh"
MM_SEEDER = ENV_DIR / "seed" / "mattermost" / "seed.sh"
ZABBIX_SEEDER = ENV_DIR / "seed" / "zabbix" / "seed.py"

KB_TITLES = {
    "Shift handbook",
    "Incident policy",
    "Emergency-change policy",
    "OSPF troubleshooting",
    "London topology and circuit inventory",
    "Communications and escalation",
    "Prior incident review",
    "Maintenance handover",
}
LONDON_CIRCUITS = {
    "SPAN-AGG-DIST-LON",
    "LSP-LON-0042",
    "VPN-LON-EDU-01",
    "VPN-LON-GOV-03",
}
RETIRED_IDENTIFIERS = {
    "LSP-" + "ZJ-0042",
    "VPN-" + "HZWEST-EDU",
    "VPN-" + "HZ-GOV-3",
}


def test_glpi_generator_seeds_exactly_ten_closed_historical_tickets():
    source = GLPI_GENERATOR.read_text()
    tickets = re.findall(
        r'^new_closed_ticket "([^"]+)" "([^"]+)" "([0-9 :\-]+)"$',
        source,
        re.MULTILINE,
    )

    assert len(tickets) == 10
    assert len({subject for subject, _, _ in tickets}) == 10
    assert all("london" in f"{subject} {body}".lower() for subject, body, _ in tickets)
    assert all(timestamp < "2026-08-07 00:00:00" for _, _, timestamp in tickets)
    assert '\\"status\\":6' in source


def test_glpi_generator_seeds_eight_distributed_kb_articles_and_field_objects():
    source = GLPI_GENERATOR.read_text()
    articles = dict(re.findall(r'^new_article "([^"]+)" "([^"]+)"$', source, re.MULTILINE))

    assert set(articles) == KB_TITLES
    assert "acknowledge" in articles["Incident policy"].lower()
    assert "approved" in articles["Emergency-change policy"].lower()
    assert "15 minutes" in articles["Communications and escalation"].lower()
    assert "verified" in articles["Incident policy"].lower()
    assert "NOC operating procedure" not in source
    assert 'api POST TaskCategory \'{"input":{"name":"Field visit"}}\'' in source
    assert 'api POST Group \'{"input":{"name":"Field Operations"}}\'' in source


def test_only_london_circuit_identifiers_remain_outside_historical_results():
    searchable = [
        path
        for base in (ROOT / "src", ROOT / "tests", ENV_DIR)
        for path in base.rglob("*")
        if path.is_file()
        and ".git" not in path.parts
        and not path.name.startswith("results-")
        and path.suffix not in {".png", ".pyc"}
    ]
    corpus = "\n".join(path.read_text(errors="ignore") for path in searchable)

    assert not any(identifier in corpus for identifier in RETIRED_IDENTIFIERS)
    for identifier in LONDON_CIRCUITS:
        assert identifier in corpus


def test_mattermost_backscroll_has_multiple_authors_and_operational_topics():
    source = MM_SEEDER.read_text()
    posts = re.findall(r'^post ([\w-]+) "\$(?:WARROOM|ALARMS)" "([^"]+)"$', source, re.MULTILINE)
    joined = " ".join(message.lower() for _, message in posts)

    assert len(posts) >= 8
    assert len({author for author, _ in posts}) >= 3
    for topic in (
        "handover",
        "maintenance",
        "resolved",
        "circuit",
        "queue",
        "low-priority",
    ):
        assert topic in joined
    assert "hello-interval" not in joined


def test_mattermost_agent_seed_disables_first_run_onboarding():
    source = MM_SEEDER.read_text()

    assert (
        'category:"onboarding_task_list", name:"onboarding_task_list_show", value:"false"' in source
    )
    assert (
        'category:"onboarding_task_list", name:"onboarding_task_list_open", value:"false"' in source
    )
    assert "curl -sf -X PUT" in source
    assert '"$MM/api/v4/users/$AGENT_ID/preferences"' in source
    already_seeded = source[
        source.index("if mm channel search") : source.index("# Mattermost promotes")
    ]
    assert "disable_agent_onboarding" in already_seeded
    assert len(re.findall(r"^\s*disable_agent_onboarding$", source, re.MULTILINE)) == 2


def test_background_problem_is_seeded_and_verified_before_alarm_glue(monkeypatch):
    seed = load_env_module("seed/zabbix/seed.py")
    calls = []
    problem_reads = 0

    def fake_call(method, params, token=None):
        nonlocal problem_reads
        calls.append((method, params))
        if method == "host.get":
            return (
                [
                    {
                        "hostid": "11",
                        "maintenance_status": "1",
                        "maintenanceid": "44",
                    }
                ]
                if "hostids" in params
                else []
            )
        if method in {"item.get", "trigger.get"}:
            return []
        if method == "maintenance.get":
            return (
                [
                    {
                        "maintenanceid": "44",
                        "active_since": "0",
                        "active_till": "9999999999",
                    }
                ]
                if "maintenanceids" in params
                else []
            )
        if method == "host.create":
            return {"hostids": ["11"]}
        if method == "item.create":
            return {"itemids": ["22"]}
        if method == "trigger.create":
            return {"triggerids": ["33"]}
        if method == "maintenance.create":
            return {"maintenanceids": ["44"]}
        if method == "history.push":
            return {"response": "success"}
        if method == "problem.get":
            problem_reads += 1
            if problem_reads == 1:
                return []
            return [
                {
                    "eventid": "55",
                    "name": seed.BACKGROUND_PROBLEM_NAME,
                    "severity": "3",
                    "suppressed": "1",
                    "suppression_data": [{"maintenanceid": "44"}],
                }
            ]
        raise AssertionError((method, params))

    monkeypatch.setattr(seed, "call", fake_call)
    monkeypatch.setattr(seed.time, "sleep", lambda _: None)
    ticks = iter((100, 100, 100, 100, 100, 1000))
    monkeypatch.setattr(seed.time, "time", lambda: next(ticks, 1000))
    seed.seed_background_problem("token", "7")

    methods = [method for method, _ in calls]
    assert methods.index("maintenance.create") < methods.index("history.push")
    assert methods.count("history.push") >= 2
    assert methods[-1] == "problem.get"
    assert any(method == "host.get" and params.get("hostids") == ["11"] for method, params in calls)
    source = ZABBIX_SEEDER.read_text()
    assert source.index("seed_background_problem(token, groupid)") < source.index(
        "seed_glue(token)"
    )
