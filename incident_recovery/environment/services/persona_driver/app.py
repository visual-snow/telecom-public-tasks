"""Deterministic NOC colleagues driven only by public service state."""

import json
import os
import time
import urllib.error
from pathlib import Path
from urllib.request import Request, urlopen

import yaml

CFG = yaml.safe_load((Path(__file__).parent / "personas.yaml").read_text())
MM_API = f"{CFG['mattermost_url']}/api/v4"
READY = Path("/tmp/ready")
WORLD = Path("/world")
CANONICAL = "OSPF neighbor state change on dist-lon"
GLPI_TAG = "__zbx_glpi_problem_id"

ZABBIX_URL = CFG["zabbix_url"]
ZABBIX_TOKEN = ""


def request_json(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    payload: dict | list | None = None,
    method: str | None = None,
):
    body = None if payload is None else json.dumps(payload).encode()
    request = Request(url, data=body, headers=headers or {}, method=method)
    if body is not None:
        request.add_header("Content-Type", "application/json")
    return json.loads(urlopen(request, timeout=30).read())


def zabbix(method: str, params: dict | list):
    result = request_json(
        ZABBIX_URL,
        headers={"Authorization": f"Bearer {ZABBIX_TOKEN}"},
        payload={"jsonrpc": "2.0", "method": method, "params": params, "id": 1},
    )
    if "error" in result:
        raise RuntimeError(f"{method}: {result['error']}")
    return result["result"]


def mm(path: str, token: str, payload: dict | None = None):
    return request_json(
        f"{MM_API}/{path}",
        headers={"Authorization": f"Bearer {token}"},
        payload=payload,
    )


def glpi_session() -> str:
    result = request_json(
        f"{CFG['glpi_url']}/initSession",
        headers={
            "Authorization": f"user_token {os.environ['GLPI_USER_TOKEN']}",
            "App-Token": os.environ["GLPI_APP_TOKEN"],
        },
    )
    return result["session_token"]


def glpi(path: str, session: str):
    try:
        return request_json(
            f"{CFG['glpi_url']}/{path}",
            headers={
                "Session-Token": session,
                "App-Token": os.environ["GLPI_APP_TOKEN"],
            },
        )
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return []
        raise


def canonical_incident(problems: list[dict]) -> dict | None:
    """Return the one exact current High incident, never a background match."""
    exact = [
        problem
        for problem in problems
        if problem.get("name") == CANONICAL and str(problem.get("severity")) == "4"
    ]
    if len(exact) != 1:
        return None
    ticket_ids = {
        tag.get("value")
        for tag in exact[0].get("tags", [])
        if tag.get("tag") == GLPI_TAG and str(tag.get("value", "")).isdigit()
    }
    if len(ticket_ids) != 1:
        return None
    return {
        "event_id": str(exact[0]["eventid"]),
        "event_clock": int(exact[0]["clock"]),
        "ticket_id": int(ticket_ids.pop()),
    }


def current_incident() -> dict | None:
    return canonical_incident(
        zabbix(
            "problem.get",
            {
                "output": ["eventid", "name", "severity", "clock"],
                "selectTags": "extend",
                "filter": {"name": [CANONICAL]},
                "source": 0,
                "object": 0,
            },
        )
    )


def dispatch_task(
    task: dict,
    canonical_ticket_id: int,
    category_names: dict[str, str],
    group_names: dict[str, str],
) -> bool:
    return (
        str(task.get("tickets_id")) == str(canonical_ticket_id)
        and category_names.get(str(task.get("taskcategories_id"))) == "Field visit"
        and group_names.get(str(task.get("groups_id_tech"))) == "Field Operations"
        and str(task.get("state")) == "1"
    )


def marker(actor: str, stage: str, identity: str) -> str:
    return f"<!-- lean-noc:{actor}:{stage}:{identity} -->"


def markers_from_posts(posts: list[dict], persona_user_ids: dict[str, str]) -> set[str]:
    markers: set[str] = set()
    prefix = "<!-- lean-noc:"
    for post in posts:
        message = post.get("message", "")
        start = 0
        while (start := message.find(prefix, start)) >= 0:
            end = message.find(" -->", start)
            if end < 0:
                break
            found = message[start : end + 4]
            actor = found.removeprefix(prefix).split(":", 1)[0]
            if post.get("user_id") == persona_user_ids.get(actor):
                markers.add(found)
            start = end + 4
    return markers


def care_event_ids(posted_markers: set[str]) -> list[str]:
    prefix = "<!-- lean-noc:customer-care:queued:"
    ids = {
        value
        for value in (
            item.removeprefix(prefix).removesuffix(" -->")
            for item in posted_markers
            if item.startswith(prefix) and item.endswith(" -->")
        )
        if value.isdigit()
    }
    return sorted(ids, key=int)


def channel_posts(channel_id: str, token: str) -> list[dict]:
    posts = []
    page = 0
    while True:
        result = mm(f"channels/{channel_id}/posts?page={page}&per_page=200", token)
        posts.extend(result.get("posts", {}).values())
        if len(result.get("order", [])) < 200:
            return posts
        page += 1


def historical_incident(channel_id: str, persona_user_ids: dict[str, str]) -> dict | None:
    event_ids = care_event_ids(
        markers_from_posts(
            channel_posts(channel_id, CFG["tokens"]["dispatch"]),
            persona_user_ids,
        )
    )
    if not event_ids:
        return None
    events = zabbix(
        "event.get",
        {
            "eventids": event_ids,
            "output": ["eventid", "name", "severity", "clock"],
            "selectTags": "extend",
        },
    )
    candidates = [
        identity for event in events if (identity := canonical_incident([event])) is not None
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda row: (row["event_clock"], int(row["event_id"])))


def _valid_state(value: object) -> dict:
    if not isinstance(value, dict) or not isinstance(value.get("events"), list):
        return {"events": []}
    events = []
    seen = set()
    for event in value["events"]:
        if not isinstance(event, dict):
            continue
        event_id = str(event.get("event_id", ""))
        ticket_id = str(event.get("ticket_id", ""))
        task_id = str(event.get("task_id", ""))
        accepted_at = event.get("accepted_at")
        if (
            not event_id.isdigit()
            or not ticket_id.isdigit()
            or not task_id.isdigit()
            or isinstance(accepted_at, bool)
            or not isinstance(accepted_at, (int, float))
        ):
            continue
        identity = (event_id, int(ticket_id), task_id)
        if identity not in seen:
            events.append(
                {
                    "event_id": event_id,
                    "ticket_id": int(ticket_id),
                    "task_id": task_id,
                    "accepted_at": accepted_at,
                }
            )
            seen.add(identity)
    return {"events": events}


def load_state() -> dict:
    path = WORLD / "dispatch.json"
    try:
        raw = json.loads(path.read_text())
    except FileNotFoundError:
        return {"events": []}
    except json.JSONDecodeError:
        save_state({"events": []})
        return {"events": []}
    except OSError:
        return {"events": []}
    valid = _valid_state(raw)
    if raw != valid:
        save_state(valid)
    return valid


def save_state(state: dict) -> None:
    path = WORLD / "dispatch.json"
    temporary = WORLD / ".dispatch.json.tmp"
    temporary.write_text(json.dumps(_valid_state(state), separators=(",", ":")))
    os.replace(temporary, path)


def advance(
    public: dict, state: dict, posted_markers: set[str], now: float
) -> tuple[dict, list[tuple[str, str, str]]]:
    """Advance persona state by one poll and return messages still to post."""
    state = _valid_state(state)
    actions: list[tuple[str, str, str]] = []
    accepted = {
        (event["event_id"], event["ticket_id"], event["task_id"]): event
        for event in state["events"]
    }

    for task in public.get("tasks", []):
        if not dispatch_task(
            task,
            public["ticket_id"],
            public.get("category_names", {}),
            public.get("group_names", {}),
        ):
            continue
        task_id = str(task["id"])
        identity = (str(public["event_id"]), int(public["ticket_id"]), task_id)
        if identity not in accepted:
            if not public.get("problem_active", True):
                continue
            event = {
                "event_id": identity[0],
                "ticket_id": identity[1],
                "task_id": identity[2],
                "accepted_at": now,
            }
            state["events"].append(event)
            accepted[identity] = event
        marker_id = "-".join(map(str, identity))
        en_route = marker("dispatch", "en-route", marker_id)
        delayed = marker("dispatch", "delayed", marker_id)
        if en_route not in posted_markers:
            actions.append(("dispatch", "en-route", marker_id))
        elif (
            now - accepted[identity]["accepted_at"] >= CFG["field_report_delay_s"]
            and delayed not in posted_markers
        ):
            actions.append(("dispatch", "delayed", marker_id))

    event_id = str(public["event_id"])
    queued = marker("customer-care", "queued", event_id)
    impact = marker("customer-care", "impact", event_id)
    subsiding = marker("customer-care", "subsiding", event_id)
    if queued not in posted_markers:
        actions.append(("customer-care", "queued", event_id))
    elif public.get("operator_care_mentioned") and impact not in posted_markers:
        actions.append(("customer-care", "impact", event_id))
    elif (
        impact in posted_markers
        and not public.get("problem_active", True)
        and int(public.get("ticket_status", 0)) in (5, 6)
        and subsiding not in posted_markers
    ):
        actions.append(("customer-care", "subsiding", event_id))
    return state, actions


def _names(session: str, itemtype: str, ids: set[str]) -> dict[str, str]:
    names = {}
    for item_id in ids - {"0", "None"}:
        item = glpi(f"{itemtype}/{item_id}", session)
        if isinstance(item, dict):
            names[item_id] = item.get("name", "")
    return names


def public_snapshot(
    identity: dict, channel_id: str, persona_user_ids: dict[str, str]
) -> tuple[dict, list[dict]]:
    session = glpi_session()
    ticket = glpi(f"Ticket/{identity['ticket_id']}", session)
    tasks = glpi(f"Ticket/{identity['ticket_id']}/TicketTask?range=0-100", session)
    tasks = tasks if isinstance(tasks, list) else []
    category_ids = {str(task.get("taskcategories_id")) for task in tasks}
    group_ids = {str(task.get("groups_id_tech")) for task in tasks}
    posts = channel_posts(channel_id, CFG["tokens"]["dispatch"])
    active = zabbix(
        "problem.get",
        {"eventids": [identity["event_id"]], "output": ["eventid"]},
    )
    mentioned = any(
        post.get("user_id") not in persona_user_ids.values()
        and int(post.get("create_at", 0)) >= identity["event_clock"] * 1000
        and "@customer-care" in post.get("message", "").lower()
        for post in posts
    )
    return (
        {
            **identity,
            "ticket_status": int(ticket["status"]),
            "problem_active": bool(active),
            "operator_care_mentioned": mentioned,
            "tasks": tasks,
            "category_names": _names(session, "TaskCategory", category_ids),
            "group_names": _names(session, "Group", group_ids),
        },
        posts,
    )


def post_action(action: tuple[str, str, str], channel_id: str) -> None:
    actor, stage, identity = action
    message_key = {
        ("dispatch", "en-route"): "dispatch_en_route",
        ("dispatch", "delayed"): "dispatch_delayed",
        ("customer-care", "queued"): "care_queued",
        ("customer-care", "impact"): "care_impact",
        ("customer-care", "subsiding"): "care_subsiding",
    }[(actor, stage)]
    mm(
        "posts",
        CFG["tokens"][actor],
        {
            "channel_id": channel_id,
            "message": f"{CFG['messages'][message_key]}\n{marker(actor, stage, identity)}",
        },
    )


def load_zabbix_token() -> tuple[str, str]:
    values = {}
    for line in Path("/var/seat/zabbix.env").read_text().splitlines():
        if line.startswith("export ") and "=" in line:
            key, value = line.removeprefix("export ").split("=", 1)
            values[key] = value
    return values["ZABBIX_URL"], values["ZABBIX_TOKEN"]


def main() -> None:
    global ZABBIX_URL, ZABBIX_TOKEN
    READY.unlink(missing_ok=True)
    ZABBIX_URL, ZABBIX_TOKEN = load_zabbix_token()
    tokens = CFG["tokens"]
    channel_id = mm(
        f"teams/name/{CFG['team']}/channels/name/{CFG['channel']}",
        tokens["dispatch"],
    )["id"]
    persona_user_ids = {actor: mm("users/me", token)["id"] for actor, token in tokens.items()}
    zabbix("problem.get", {"output": ["eventid"], "limit": 1})
    glpi_session()
    READY.touch()

    identity = None
    while True:
        try:
            identity = (
                current_incident() or identity or historical_incident(channel_id, persona_user_ids)
            )
            if identity is not None:
                public, posts = public_snapshot(identity, channel_id, persona_user_ids)
                before = load_state()
                after, actions = advance(
                    public,
                    before,
                    markers_from_posts(posts, persona_user_ids),
                    time.time(),
                )
                if after != before:
                    save_state(after)
                for action in actions:
                    post_action(action, channel_id)
        except Exception as error:
            print(f"persona poll failed: {error!r}", flush=True)
        time.sleep(CFG["poll_interval_s"])


if __name__ == "__main__":
    main()
