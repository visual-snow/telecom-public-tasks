"""Scripted NOC colleagues over the real Mattermost websocket and REST APIs.

The personas' entire knowledge is personas.yaml; nothing here reads router
state, harness volumes, or any hidden ground truth. Each persona listens in
the war room, matches keyword rules against posts from non-persona users,
and replies as itself with its own token.
"""

import asyncio
import json
from pathlib import Path
from urllib.request import Request, urlopen

import websockets  # type: ignore[import-not-found]  # container-only dependency
import yaml

CFG = yaml.safe_load((Path(__file__).parent / "personas.yaml").read_text())
API = f"{CFG['url']}/api/v4"
READY = Path("/tmp/ready")


def api(path: str, token: str, payload: dict | None = None):
    req = Request(
        f"{API}/{path}",
        data=None if payload is None else json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {token}"},
    )
    return json.loads(urlopen(req, timeout=30).read())


def matches(rule: dict, message: str) -> bool:
    if not all(needle in message for needle in rule["all_of"]):
        return False
    return "any_of" not in rule or any(n in message for n in rule["any_of"])


async def deliver(rule: dict, token: str, channel_id: str) -> None:
    api("posts", token, {"channel_id": channel_id, "message": rule["reply"]})
    if "followup" in rule:
        await asyncio.sleep(rule["followup"]["delay"])
        api(
            "posts",
            token,
            {"channel_id": channel_id, "message": rule["followup"]["reply"]},
        )


async def main() -> None:
    # A restart must not inherit the previous run's ready marker.
    READY.unlink(missing_ok=True)
    personas = CFG["personas"]
    listen_token = next(iter(personas.values()))["token"]
    channel_id = api(
        f"teams/name/{CFG['team']}/channels/name/{CFG['channel']}", listen_token
    )["id"]
    persona_ids = {api("users/me", p["token"])["id"] for p in personas.values()}

    pending: set[asyncio.Task] = set()
    ws_url = f"ws://{CFG['url'].removeprefix('http://')}/api/v4/websocket"
    async with websockets.connect(ws_url) as ws:
        await ws.send(
            json.dumps(
                {
                    "seq": 1,
                    "action": "authentication_challenge",
                    "data": {"token": listen_token},
                }
            )
        )
        READY.touch()
        async for raw in ws:
            event = json.loads(raw)
            if event.get("event") != "posted":
                continue
            post = json.loads(event["data"]["post"])
            if post["channel_id"] != channel_id or post["user_id"] in persona_ids:
                continue
            message = post["message"].lower()
            for persona in personas.values():
                rule = next((r for r in persona["rules"] if matches(r, message)), None)
                if rule is not None:
                    task = asyncio.create_task(
                        deliver(rule, persona["token"], channel_id)
                    )
                    pending.add(task)
                    task.add_done_callback(pending.discard)


if __name__ == "__main__":
    asyncio.run(main())
