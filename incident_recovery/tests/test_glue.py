"""A live fault flows through Zabbix actions into GLPI and Mattermost.

One injection serves both assertions; new-ticket and new-post baselines are
captured before the fault so stale artifacts from earlier injections cannot
produce a vacuous pass.
"""

import json

import pytest

from incident_recovery.scorer import _ticket_matches_fault
from incident_recovery.solver import CANONICAL_EVENT_NAME

from .conftest import (
    glpi,
    inject_ghost_change,
    mm_get,
    post_as_agent,
    revert_ghost_change,
    wait_until,
    zbx,
)

GLUE_TIMEOUT_S = 180


def ticket_ids() -> set[str]:
    return {t["id"] for t in glpi("Ticket?range=0-200")}


@pytest.fixture(scope="module")
def glue_fault(world):
    alarms = mm_get("teams/name/noc/channels/name/noc-alarms")["id"]
    baseline = {
        "alarms_channel": alarms,
        "marker_post": post_as_agent(alarms, "glue contract baseline marker"),
        "tickets": ticket_ids(),
    }
    inject_ghost_change()
    yield baseline
    revert_ghost_change()


def test_fault_creates_glpi_ticket(glue_fault):
    def new_span_ticket() -> bool:
        tickets = glpi("Ticket?range=0-200")
        return any(
            t["id"] not in glue_fault["tickets"] and _ticket_matches_fault(t["name"])
            for t in tickets
        )

    wait_until(new_span_ticket, GLUE_TIMEOUT_S, "no ticket auto-raised", interval=10)


def test_fault_posts_to_alarm_channel(glue_fault):
    # The webhook's alarm mode posts the alert as a message attachment (the
    # post's message body stays empty), so match on the raw post objects.
    def problem_posted() -> bool:
        data = mm_get(
            f"channels/{glue_fault['alarms_channel']}/posts"
            f"?after={glue_fault['marker_post']}&per_page=60"
        )
        return any("Problem: " in json.dumps(data["posts"][pid]) for pid in data["order"])

    wait_until(problem_posted, GLUE_TIMEOUT_S, "no alarm post", interval=10)


def test_agent_can_acknowledge_problem(glue_fault):
    # event.acknowledge needs a live problem, so it rides this module's
    # injection.
    wait_until(
        lambda: (
            zbx(
                "problem.get",
                {"output": ["eventid"], "filter": {"name": [CANONICAL_EVENT_NAME]}},
            )
            != []
        ),
        120,
        "canonical problem not available to acknowledge",
    )
    eventid = zbx(
        "problem.get",
        {"output": ["eventid"], "filter": {"name": [CANONICAL_EVENT_NAME]}},
    )[0]["eventid"]
    zbx("event.acknowledge", {"eventids": [eventid], "action": 2})
    acked = zbx("problem.get", {"eventids": [eventid], "output": ["acknowledged"]})
    assert acked[0]["acknowledged"] == "1"
