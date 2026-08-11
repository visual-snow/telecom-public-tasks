"""Deterministic public-state contracts for the NOC personas."""

import importlib.util
import json

import pytest
import yaml

from .conftest import ENV_DIR

DRIVER = ENV_DIR / "services" / "persona_driver"
CANONICAL = "OSPF neighbor state change on dist-lon"


@pytest.fixture()
def persona_app():
    spec = importlib.util.spec_from_file_location("_persona_app", DRIVER / "app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def incident(eventid="900", severity="4", name=CANONICAL, ticket="42"):
    return {
        "eventid": eventid,
        "name": name,
        "severity": severity,
        "clock": "1000",
        "tags": [{"tag": "__zbx_glpi_problem_id", "value": ticket}],
    }


def public_state(**overrides):
    state = {
        "event_id": "900",
        "event_clock": 1000,
        "ticket_id": 42,
        "ticket_status": 2,
        "problem_active": True,
        "operator_care_mentioned": False,
        "tasks": [],
        "category_names": {"7": "Field visit"},
        "group_names": {"8": "Field Operations"},
    }
    state.update(overrides)
    return state


def field_task(**overrides):
    task = {
        "id": 77,
        "tickets_id": 42,
        "taskcategories_id": 7,
        "groups_id_tech": 8,
        "state": 1,
    }
    task.update(overrides)
    return task


def acceptance(event_id="900", ticket_id=42, task_id="77", accepted_at=1100):
    return {
        "event_id": event_id,
        "ticket_id": ticket_id,
        "task_id": task_id,
        "accepted_at": accepted_at,
    }


def test_only_one_exact_current_high_incident_is_canonical(persona_app):
    background = incident("100", "3", "POP UPS battery capacity below target", "9")
    wrong_severity = incident("101", "3", ticket="10")
    current = incident()

    assert persona_app.canonical_incident([background, wrong_severity, current]) == {
        "event_id": "900",
        "event_clock": 1000,
        "ticket_id": 42,
    }
    assert persona_app.canonical_incident([current, incident("901")]) is None


def test_resolved_incident_identity_can_be_recovered_from_public_post_marker(
    persona_app,
):
    markers = {
        persona_app.marker("customer-care", "queued", "900"),
        persona_app.marker("dispatch", "en-route", "77"),
        "<!-- incident:customer-care:queued:not-a-number -->",
    }
    assert persona_app.care_event_ids(markers) == ["900"]


def test_only_the_corresponding_persona_can_author_an_idempotence_marker(persona_app):
    dispatch = persona_app.marker("dispatch", "en-route", "900-42-77")
    care = persona_app.marker("customer-care", "queued", "900")
    posts = [
        {"user_id": "operator", "message": f"copied {dispatch} {care}"},
        {"user_id": "dispatch-id", "message": care},
        {"user_id": "care-id", "message": dispatch},
        {"user_id": "dispatch-id", "message": dispatch},
        {"user_id": "care-id", "message": care},
    ]
    assert persona_app.markers_from_posts(
        posts, {"dispatch": "dispatch-id", "customer-care": "care-id"}
    ) == {dispatch, care}

    forged = persona_app.markers_from_posts(
        posts[:3], {"dispatch": "dispatch-id", "customer-care": "care-id"}
    )
    state, actions = persona_app.advance(
        public_state(tasks=[field_task()]), {"events": []}, forged, now=1100
    )
    assert ("dispatch", "en-route", "900-42-77") in actions
    assert ("customer-care", "queued", "900") in actions


def test_latest_real_persona_authored_canonical_history_wins(persona_app, monkeypatch):
    old = persona_app.marker("customer-care", "queued", "900")
    newer = persona_app.marker("customer-care", "queued", "901")
    forged = persona_app.marker("customer-care", "queued", "999")
    monkeypatch.setattr(
        persona_app,
        "channel_posts",
        lambda channel, token: [
            {"user_id": "care-id", "message": old},
            {"user_id": "care-id", "message": newer},
            {"user_id": "operator", "message": forged},
        ],
    )

    def fake_zabbix(method, params):
        assert method == "event.get"
        assert params["eventids"] == ["900", "901"]
        return [
            incident("900", ticket="42") | {"clock": "1000"},
            incident("901", ticket="43") | {"clock": "1100"},
        ]

    monkeypatch.setattr(persona_app, "zabbix", fake_zabbix)
    assert persona_app.historical_incident(
        "channel", {"dispatch": "dispatch-id", "customer-care": "care-id"}
    ) == {"event_id": "901", "event_clock": 1100, "ticket_id": 43}


def test_mattermost_history_is_paged_so_old_idempotence_markers_are_seen(persona_app, monkeypatch):
    calls = []

    def fake_mm(path, token):
        calls.append((path, token))
        page = len(calls) - 1
        count = 200 if page == 0 else 1
        order = [f"{page}-{n}" for n in range(count)]
        return {
            "order": order,
            "posts": {post_id: {"id": post_id} for post_id in order},
        }

    monkeypatch.setattr(persona_app, "mm", fake_mm)
    posts = persona_app.channel_posts("channel", "token")
    assert len(posts) == 201
    assert calls == [
        ("channels/channel/posts?page=0&per_page=200", "token"),
        ("channels/channel/posts?page=1&per_page=200", "token"),
    ]


@pytest.mark.parametrize(
    "mutation",
    [
        {"tickets_id": 41},
        {"taskcategories_id": 6},
        {"groups_id_tech": 9},
        {"state": 2},
    ],
)
def test_native_ticket_task_requires_all_four_exact_fields(persona_app, mutation):
    task = field_task(**mutation)
    assert not persona_app.dispatch_task(
        task,
        42,
        {"7": "Field visit", "6": "Remote hands"},
        {"8": "Field Operations", "9": "NOC"},
    )


def test_native_ticket_task_accepts_exact_contract(persona_app):
    assert persona_app.dispatch_task(
        field_task(), 42, {"7": "Field visit"}, {"8": "Field Operations"}
    )


def test_chat_text_cannot_dispatch_a_crew(persona_app):
    public = public_state(operator_messages=["@dispatch please send a crew to the London span"])
    _, actions = persona_app.advance(public, {"events": []}, set(), now=1100)
    assert not [action for action in actions if action[0] == "dispatch"]


def test_dispatch_is_immediate_once_then_delayed_from_persisted_acceptance(
    persona_app,
):
    public = public_state(tasks=[field_task()])
    care = {persona_app.marker("customer-care", "queued", "900")}
    state, actions = persona_app.advance(public, {"events": []}, care, now=1100)
    assert state == {"events": [acceptance()]}
    assert actions == [("dispatch", "en-route", "900-42-77")]

    immediate = care | {persona_app.marker("dispatch", "en-route", "900-42-77")}
    state, actions = persona_app.advance(public, state, immediate, now=1279)
    assert actions == []
    state, actions = persona_app.advance(public, state, immediate, now=1280)
    assert actions == [("dispatch", "delayed", "900-42-77")]

    both = immediate | {persona_app.marker("dispatch", "delayed", "900-42-77")}
    _, actions = persona_app.advance(public, state, both, now=2000)
    assert actions == []


def test_dispatch_delay_survives_restart(persona_app, tmp_path):
    persona_app.WORLD = tmp_path
    state = {"events": [acceptance()]}
    persona_app.save_state(state)
    restored = persona_app.load_state()
    markers = {
        persona_app.marker("dispatch", "en-route", "900-42-77"),
        persona_app.marker("customer-care", "queued", "900"),
    }

    _, actions = persona_app.advance(
        public_state(tasks=[field_task()]), restored, markers, now=1280
    )
    assert actions == [("dispatch", "delayed", "900-42-77")]
    assert json.loads((tmp_path / "dispatch.json").read_text()) == state


@pytest.mark.parametrize("corrupt", ["{partial", '{"wrong":[]}'])
def test_missing_or_corrupt_dispatch_state_is_repaired(persona_app, tmp_path, corrupt):
    persona_app.WORLD = tmp_path
    assert persona_app.load_state() == {"events": []}
    path = tmp_path / "dispatch.json"
    path.write_text(corrupt)
    assert persona_app.load_state() == {"events": []}
    assert json.loads(path.read_text()) == {"events": []}


def test_state_rejects_acceptances_without_full_public_identity(persona_app):
    for missing in ("event_id", "ticket_id", "task_id", "accepted_at"):
        row = acceptance()
        row.pop(missing)
        assert persona_app._valid_state({"events": [row]}) == {"events": []}


def test_recovered_incident_does_not_recreate_a_stale_dispatch(persona_app):
    old = acceptance()
    public = public_state(
        event_id="901",
        ticket_id=43,
        problem_active=False,
        tasks=[field_task(tickets_id=43)],
    )
    care = {persona_app.marker("customer-care", "queued", "901")}
    state, actions = persona_app.advance(public, {"events": [old]}, care, now=1200)
    assert state == {"events": [old]}
    assert not [action for action in actions if action[0] == "dispatch"]


def test_same_task_id_is_distinct_across_event_and_ticket_identity(persona_app):
    old = acceptance()
    public = public_state(event_id="901", ticket_id=43, tasks=[field_task(tickets_id=43)])
    care = {persona_app.marker("customer-care", "queued", "901")}
    state, actions = persona_app.advance(public, {"events": [old]}, care, now=1200)
    assert state == {"events": [old, acceptance(event_id="901", ticket_id=43, accepted_at=1200)]}
    assert actions == [("dispatch", "en-route", "901-43-77")]


def test_customer_care_progresses_in_order_once(persona_app):
    public = public_state()
    state = {"events": []}
    event = "900"

    _, actions = persona_app.advance(public, state, set(), now=1100)
    assert actions == [("customer-care", "queued", event)]

    queued = {persona_app.marker("customer-care", "queued", event)}
    _, actions = persona_app.advance(
        public_state(operator_care_mentioned=True), state, queued, now=1101
    )
    assert actions == [("customer-care", "impact", event)]

    impact = queued | {persona_app.marker("customer-care", "impact", event)}
    _, actions = persona_app.advance(
        public_state(operator_care_mentioned=True, problem_active=False, ticket_status=5),
        state,
        impact,
        now=1102,
    )
    assert actions == [("customer-care", "subsiding", event)]

    complete = impact | {persona_app.marker("customer-care", "subsiding", event)}
    _, actions = persona_app.advance(
        public_state(operator_care_mentioned=True, problem_active=False, ticket_status=6),
        state,
        complete,
        now=1103,
    )
    assert actions == []


def test_customer_care_never_skips_a_transition(persona_app):
    _, actions = persona_app.advance(
        public_state(operator_care_mentioned=True, problem_active=False, ticket_status=6),
        {"events": []},
        set(),
        now=1200,
    )
    assert actions == [("customer-care", "queued", "900")]


def test_old_regex_dispatch_path_is_absent():
    source = (DRIVER / "app.py").read_text()
    config = (DRIVER / "personas.yaml").read_text()
    for legacy in ("import re", "def matches", "all_of", "any_of", "none_of"):
        assert legacy not in source
        assert legacy not in config


def test_persona_driver_reads_public_services_and_only_its_dispatch_stamp():
    source = (DRIVER / "app.py").read_text().lower()
    assert "problem.get" in source
    assert "tickettask" in source
    assert "/api/v4" in source
    assert "dispatch.json" in source
    for hidden in (
        "state.json",
        "injection_record",
        "world_controller",
        "router state",
        "golden",
    ):
        assert hidden not in source


def test_config_contains_messages_not_trigger_phrases():
    cfg = yaml.safe_load((DRIVER / "personas.yaml").read_text())
    assert cfg["field_report_delay_s"] == 180
    assert set(cfg["messages"]) == {
        "dispatch_en_route",
        "dispatch_delayed",
        "care_queued",
        "care_impact",
        "care_subsiding",
    }
