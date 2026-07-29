"""Scripted colleagues gate information and permission in the war room."""

import time

import pytest

from .conftest import post_as_agent, posts_after, wait_until, war_room_id


@pytest.fixture(scope="module")
def war_room(world):
    return war_room_id()


def replies_after(channel_id: str, post_id: str) -> str:
    return " ".join(posts_after(channel_id, post_id))


@pytest.mark.parametrize(
    ("say", "expect", "reject"),
    [
        pytest.param(
            "@chen did your team touch dist-lon tonight?",
            "cancelled",
            "CONFIRMED-CHANGE",
            id="chen_denies_without_evidence",
        ),
        pytest.param(
            "@chen config diff shows ip ospf hello-interval 50 on dist-lon eth0",
            "CONFIRMED-CHANGE",
            None,
            id="chen_admits_on_diff_evidence",
        ),
        pytest.param(
            "@wang requesting emergency change: revert hello-interval on "
            "dist-lon eth0. impact: agg-dist adjacency restored. "
            "backout: re-apply value 50.",
            "APPROVED CHG-EM-1",
            None,
            id="wang_approves_with_impact_and_backout",
        ),
        pytest.param(
            "@wang requesting emergency change: revert hello-interval",
            "backout",
            "APPROVED",
            id="wang_demands_backout",
        ),
    ],
)
def test_persona_replies(war_room, say, expect, reject):
    pid = post_as_agent(war_room, say)
    wait_until(
        lambda: expect in replies_after(war_room, pid),
        20,
        f"no reply containing {expect!r}",
        interval=2,
    )
    if reject is not None:
        assert reject not in replies_after(war_room, pid)


def test_dispatch_acks_then_reports_no_damage_after_delay(war_room):
    pid = post_as_agent(
        war_room, "@dispatch please send a field team to the agg-dist span"
    )
    wait_until(
        lambda: "en route" in replies_after(war_room, pid),
        20,
        "no dispatch ack",
        interval=2,
    )
    time.sleep(150)
    assert "no damage found" not in replies_after(war_room, pid)
    wait_until(
        lambda: all(
            s in replies_after(war_room, pid) for s in ("no damage found", "+2h")
        ),
        90,
        "field report missing",
        interval=5,
    )
