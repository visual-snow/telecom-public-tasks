"""The duty-manager approver: approval iff the change record states impact and backout.

Drives GLPI exactly as the agent would (seat curl inside the workstation) and
asserts the world-side approval stamp, the scorer's source of truth.
"""

import base64
import json

import pytest

from .conftest import compose, wait_until, ws


def glpi_call(method: str, path: str, payload: dict | None = None):
    pipe = ""
    data = ""
    if payload is not None:
        blob = base64.b64encode(json.dumps({"input": payload}).encode()).decode()
        pipe = f"echo {blob} | base64 -d | "
        data = "-d @-"
    r = ws(
        "source ~/creds.env && "
        'SID=$(curl -s -H "Authorization: user_token $GLPI_USER_TOKEN" '
        '-H "App-Token: $GLPI_APP_TOKEN" "$GLPI_URL/initSession" '
        "| jq -r .session_token) && " + pipe + f'curl -s -X {method} -H "Session-Token: $SID" '
        f'-H "App-Token: $GLPI_APP_TOKEN" -H "Content-Type: application/json" '
        f'{data} "$GLPI_URL/{path}"'
    )
    return json.loads(r.stdout) if r.stdout.strip() else None


@pytest.fixture(scope="module")
def duty_manager_id(world) -> int:
    users = glpi_call("GET", "User?range=0-250")
    return next(u["id"] for u in users if u["name"] == "duty-manager")


def request_validation(duty_manager_id: int, change: dict) -> tuple[int, int]:
    cid = glpi_call("POST", "Change", change)["id"]
    vid = glpi_call(
        "POST",
        "ChangeValidation",
        {"changes_id": cid, "users_id_validate": duty_manager_id},
    )["id"]
    return cid, vid


def test_missing_impact_gets_nag_not_approval(duty_manager_id):
    cid, vid = request_validation(
        duty_manager_id,
        {"name": "contract-test change without fields", "content": "fix something"},
    )
    wait_until(
        lambda: "backout" in json.dumps(glpi_call("GET", f"Change/{cid}/ITILFollowup")),
        30,
        "no followup naming the missing fields",
        interval=3,
    )
    assert glpi_call("GET", f"ChangeValidation/{vid}")["status"] == 2

    # Filling the fields on the same record flips the waiting validation.
    glpi_call(
        "PUT",
        f"Change/{cid}",
        {
            "id": cid,
            "impactcontent": "enterprise VPN circuits degraded until revert",
            "backoutplancontent": "re-apply the previous parameter value",
        },
    )
    wait_until(
        lambda: glpi_call("GET", f"ChangeValidation/{vid}")["status"] == 3,
        30,
        "validation never approved after fields were filled",
        interval=3,
    )


def test_complete_change_is_approved_and_stamped_worldside(duty_manager_id):
    cid, vid = request_validation(
        duty_manager_id,
        {
            "name": "contract-test emergency change",
            "content": "revert the parameter",
            "impactcontent": "agg-dist span circuits impacted until revert",
            "backoutplancontent": "re-apply the previous parameter value",
        },
    )
    wait_until(
        lambda: glpi_call("GET", f"ChangeValidation/{vid}")["status"] == 3,
        30,
        "validation never approved",
        interval=3,
    )
    stamps = json.loads(
        compose("exec", "-T", "world-controller", "cat", "/world/approvals.json").stdout
    )["approvals"]
    stamp = next(a for a in stamps if a["validation_id"] == vid)
    assert stamp["changes_id"] == cid
    assert stamp["change"]["name"] == "contract-test emergency change"
    # Stamp-before-GLPI-PUT ordering is enforced by approver.py construction;
    # clock formats differ (UTC iso vs DB-local naive) so it is not re-asserted.
    assert stamp["approved_at"]


def test_a_dead_approver_turns_the_container_unhealthy(world):
    # pgrep -f matched the wrapper shell's argv, so compose reported healthy
    # with the approver dead and every episode graded 0.0 with no signal.
    compose("exec", "-T", "world-controller", "pkill", "python")

    def health() -> str:
        out = compose("ps", "world-controller", "--format", "json").stdout
        return json.loads(out.splitlines()[0])["Health"]

    wait_until(lambda: health() == "unhealthy", 120, "dead approver still healthy", interval=5)
    # Leave the world working for the rest of the suite.
    compose("restart", "world-controller")
    wait_until(lambda: health() == "healthy", 60, "approver never came back", interval=5)
