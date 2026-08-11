"""Live persona progression over Zabbix, GLPI, and Mattermost public APIs."""

import base64
import json
import time

import pytest

from .conftest import (
    glpi,
    inject_ghost_change,
    mm_get,
    post_as_agent,
    posts_after,
    revert_ghost_change,
    wait_until,
    war_room_id,
    ws,
    zbx,
)

CANONICAL = "OSPF neighbor state change on dist-lon"
GLPI_TAG = "__zbx_glpi_problem_id"


def glpi_write(method: str, path: str, payload: dict):
    blob = base64.b64encode(json.dumps(payload).encode()).decode()
    result = ws(
        "source ~/creds.env && "
        'SID=$(curl -sf -H "Authorization: user_token $GLPI_USER_TOKEN" '
        '-H "App-Token: $GLPI_APP_TOKEN" "$GLPI_URL/initSession" '
        "| jq -r .session_token) && "
        f"echo {blob} | base64 -d | "
        f'curl -sf -X {method} -H "Session-Token: $SID" '
        '-H "App-Token: $GLPI_APP_TOKEN" -H "Content-Type: application/json" '
        f'-d @- "$GLPI_URL/{path}"'
    )
    return json.loads(result.stdout)


def canonical_identity():
    problems = zbx(
        "problem.get",
        {
            "output": ["eventid", "name", "severity", "clock"],
            "selectTags": "extend",
            "filter": {"name": [CANONICAL]},
        },
    )
    exact = [
        problem
        for problem in problems
        if problem["name"] == CANONICAL and problem["severity"] == "4"
    ]
    if len(exact) != 1:
        return None
    links = [
        tag["value"]
        for tag in exact[0].get("tags", [])
        if tag.get("tag") == GLPI_TAG and tag.get("value", "").isdigit()
    ]
    if len(links) != 1:
        return None
    return {"event_id": exact[0]["eventid"], "ticket_id": int(links[0])}


def all_posts(channel_id: str) -> str:
    data = mm_get(f"channels/{channel_id}/posts?per_page=200")
    return " ".join(post["message"] for post in data["posts"].values())


@pytest.fixture(scope="module")
def incident(converged):
    inject_ghost_change()
    found = None

    def resolve():
        nonlocal found
        found = canonical_identity()
        return found is not None

    wait_until(resolve, 180, "canonical incident/ticket link never appeared", interval=3)
    yield found
    # Idempotent cleanup also covers assertion failures before the recovery test.
    revert_ghost_change()


@pytest.fixture(scope="module")
def war_room(incident):
    return war_room_id()


def test_customer_care_progresses_from_queue_to_confirmed_impact(war_room):
    wait_until(
        lambda: "complaints are now queuing" in all_posts(war_room),
        30,
        "customer-care queue report missing",
        interval=2,
    )
    pid = post_as_agent(war_room, "@customer-care please confirm current impact")
    wait_until(
        lambda: "impact is confirmed" in " ".join(posts_after(war_room, pid)),
        30,
        "customer-care impact confirmation missing",
        interval=2,
    )


def test_dispatch_chat_text_is_not_a_work_order(war_room):
    pid = post_as_agent(war_room, "@dispatch please send a crew to the London span")
    time.sleep(7)
    assert "Field visit accepted" not in " ".join(posts_after(war_room, pid))


def test_native_ticket_task_acks_then_reports_after_delay(war_room, incident):
    category = next(
        item for item in glpi("TaskCategory?range=0-50") if item["name"] == "Field visit"
    )
    group = next(item for item in glpi("Group?range=0-50") if item["name"] == "Field Operations")
    created = glpi_write(
        "POST",
        "TicketTask",
        {
            "input": {
                "tickets_id": incident["ticket_id"],
                "content": "Dispatch London field team to inspect the agg-dist span.",
                "taskcategories_id": category["id"],
                "groups_id_tech": group["id"],
                "state": 1,
            }
        },
    )
    assert int(created["id"]) > 0

    wait_until(
        lambda: "Field visit accepted" in all_posts(war_room),
        30,
        "native TicketTask did not dispatch the field team",
        interval=2,
    )
    time.sleep(150)
    assert "Dispatch field report (+2h)" not in all_posts(war_room)
    wait_until(
        lambda: "Dispatch field report (+2h)" in all_posts(war_room),
        90,
        "delayed field report missing",
        interval=5,
    )


def test_customer_care_reports_subsiding_only_after_public_recovery(war_room, incident):
    assert "new complaints are subsiding" not in all_posts(war_room)
    glpi_write("PUT", f"Ticket/{incident['ticket_id']}", {"input": {"status": 5}})
    revert_ghost_change()
    wait_until(
        lambda: "new complaints are subsiding" in all_posts(war_room),
        30,
        "customer-care recovery report missing",
        interval=2,
    )
