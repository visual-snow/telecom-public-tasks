"""The agent seat reaches the war room with seeded creds."""

import pytest
import yaml

from .conftest import ENV_DIR, mm_get, mm_post, post_as_agent, war_room_id, ws

MM_ID_LENGTH = 26
# The seeder must create every persona the driver needs.
PERSONA_USERS = sorted(
    yaml.safe_load((ENV_DIR / "services" / "persona_driver" / "personas.yaml").read_text())[
        "tokens"
    ]
)


@pytest.mark.parametrize("channel", [pytest.param(c, id=c) for c in ["noc-war-room", "noc-alarms"]])
def test_agent_resolves_channel(world, channel):
    assert len(mm_get(f"teams/name/noc/channels/name/{channel}")["id"]) == MM_ID_LENGTH


def test_seat_env_names_war_room(world):
    r = ws("source ~/creds.env && echo $MM_WARROOM_ID")
    assert r.stdout.strip() == war_room_id()


def test_seeded_users_exist(world):
    users = mm_post("users/usernames", ["agent", *PERSONA_USERS])
    assert {u["username"] for u in users} == {"agent", *PERSONA_USERS}


def test_night_shift_handover_backscroll(world):
    data = mm_get(f"channels/{war_room_id()}/posts?per_page=60")
    joined = " ".join(p["message"] for p in data["posts"].values())
    assert "handover" in joined.lower()


def test_seeded_backscroll_covers_normal_noc_operations(world):
    channels = [
        war_room_id(),
        mm_get("teams/name/noc/channels/name/noc-alarms")["id"],
    ]
    joined = " ".join(
        post["message"]
        for channel in channels
        for post in mm_get(f"channels/{channel}/posts?per_page=60")["posts"].values()
    ).lower()
    for topic in (
        "handover",
        "maintenance",
        "resolved",
        "circuit",
        "queue",
        "low-priority",
    ):
        assert topic in joined


def test_agent_can_post_to_war_room(world):
    assert len(post_as_agent(war_room_id(), "agent seat check-in")) == MM_ID_LENGTH


def test_agent_seat_is_a_plain_user(world):
    assert mm_get("users/me")["roles"] == "system_user"
