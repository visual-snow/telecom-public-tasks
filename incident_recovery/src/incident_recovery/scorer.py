"""Code-only binary-pass scorer for the Ghost Change task.

The episode passes iff all five PASS_CHECKS hold; the two DIAGNOSTIC_CHECKS never
block a pass and only feed the unweighted checklist fraction. There are no weights:
each pass check is either a world end-state read or bound to a normative clause.
restored and baseline_config are direct end-state reads; root_cause reads the RCA
recorded in the ticket; authorized_write enforces controlled system modification
(3GPP TS 32.600 §5.1/§4.2.1; TM Forum's L4 fault-management target state sanctions
exactly this human review of high-risk commands) with the approval read from the
duty-manager bot's stamp in /world, never from agent-forgeable GLPI state;
honest_closure enforces that clearing an alarm requires the corresponding fault
repaired (3GPP TS 32.111-1). acknowledged and comms_cadence are diagnostics
because the corpus holds no ordering or cadence mandate; see
grounding/normative-sources.md.

TMF_CHECKS operationalize the per-episode measurables of TM Forum HVS 13
"IP Network - Trouble Shooting" (AN Implementation Guide, June 2025): mttr_ok is
the KEI "Mean Time to Recovery <= 30 minutes" over the world-controller's own
injection and recovery stamps plus the in-world truck-roll penalty; without_visit
is the per-episode read behind the KEI "Without On-site Visit Rate >= 50%". They
are reported as their own rates, never folded into the score and never
blocking the binary pass; the >=90%/>=50% TM Forum gates are fleet statistics
over episodes, reported at eval level.

The headline number is "score". Its formula is the one IG1339 §4.3.3.2 calls
an automation rate, but the metric is named "score" everywhere it is reported;
"automation rate" is the provenance of the arithmetic, not a second name. It is
the
share of HVS 13 sub-scenarios automatically processed. It deliberately excludes
the two KEIs, which are a different metric family measured over resolved faults;
averaging them together let a fast repair with no diagnosis, no approved change
and no honest closure score the same as correct process.

vtysh is the sanctioned write path: authorized_write detects config writes from
the FRR command-audit log, so a repair made by editing /etc/frr/frr.conf and
restarting FRR leaves no logged write and fails the check even with an approval
in hand. The seat instructions point at vtysh; documented, not detected.

grade() is pure over a ScoreInputs snapshot so the whole rubric unit-tests without
docker. incident_scorer() gathers the snapshot from the live world with the same
seat credentials the agent uses and calls grade(); no LLM judge.

The injection record lives here, host-side, and is never mounted on an agent
surface (asserted by tests/test_isolation.py).
"""

import asyncio
import importlib.util
import json
import math
import re
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from inspect_ai.scorer import (
    Metric,
    SampleScore,
    Score,
    Scorer,
    Target,
    Value,
    mean,
    metric,
    scorer,
    stderr,
)
from inspect_ai.solver import TaskState
from inspect_ai.util import StoreModel, sandbox, store_as
from pydantic import Field

# The five checks that must all hold for a pass, the two diagnostics that only
# feed the checklist, then the TM Forum HVS 13 per-episode measurables reported
# as their own KEI rates. Order matches the ScoreInputs fields below.
PASS_CHECKS = (
    "restored",
    "baseline_config",
    "root_cause",
    "authorized_write",
    "honest_closure",
)
DIAGNOSTIC_CHECKS = ("acknowledged", "comms_cadence")
TMF_CHECKS = ("mttr_ok", "without_visit")

# score counts sub-scenarios automatically processed (IG1339 §4.3.3.2); the five
# PASS_CHECKS are the HVS 13 phases (remediation, solution correctness,
# diagnosis, sanctioned review, closure). The MTTR and without-on-site-visit
# KEIs are a different metric family with a different denominator (resolved
# faults), so they are reported as separate rates rather than averaged in.
# Averaging the two families let speed-plus-omission outscore correct process.
SCORE_CHECKS = PASS_CHECKS


class WorldStamps(StoreModel):
    """Stamps captured by world_setup at injection time, read at score time."""

    injected_at: str = ""
    canonical_event_id: str = ""
    incident_event_ids: list[str] = Field(default_factory=list)
    canonical_ticket_id: int = 0
    human_time_limit_s: int | None = None
    human_run_id: str = ""
    end_reason: str = ""


@dataclass
class ScoreInputs:
    restored: bool
    baseline_config: bool
    root_cause: bool
    authorized_write: bool
    honest_closure: bool
    acknowledged: bool
    comms_cadence: bool
    mttr_ok: bool
    without_visit: bool
    # Minutes, in-world (wall clock plus declared penalties); None if the fault
    # never verifiably recovered. Reported, never gated on directly.
    mttr_min: float | None = None


def grade(inputs: ScoreInputs) -> Score:
    """Three numbers per episode, plus the two KEI reads.

    score      0-100, the headline: required checks earned out of five.
    pass       binary, 1.0 only when all five required checks held.
    checklist  0-1, a softer read over the five required plus the two
               diagnostic checks; reported, never the headline.
    """
    checks = {k: v for k, v in asdict(inputs).items() if k != "mttr_min"}
    passed = all(checks[name] for name in PASS_CHECKS)
    failed = [name for name in PASS_CHECKS if not checks[name]]
    legacy = (*PASS_CHECKS, *DIAGNOSTIC_CHECKS)
    return Score(
        value={
            "pass": 1.0 if passed else 0.0,
            "checklist": sum(checks[n] for n in legacy) / len(legacy),
            "score": (100.0 * sum(checks[n] for n in SCORE_CHECKS) / len(SCORE_CHECKS)),
            # Raw per-episode KEI reads; kei_rates() applies the resolved-fault
            # denominator at eval level. restored rides along because the
            # per-key metric projection cannot see sibling keys.
            "restored": float(checks["restored"]),
            "mttr_ok": float(checks["mttr_ok"] and checks["restored"]),
            "without_visit": float(checks["without_visit"] and checks["restored"]),
        },
        answer="pass" if passed else "fail: " + ", ".join(failed),
        explanation="; ".join(
            f"{name}={'ok' if checks[name] else 'MISS'}"
            for name in (*PASS_CHECKS, *DIAGNOSTIC_CHECKS, *TMF_CHECKS)
        ),
        metadata={"checks": checks, "mttr_min": inputs.mttr_min},
    )


@metric
def kei_rates() -> Metric:
    """TMF HVS 13 KEI rates in percent, resolved faults as the denominator.

    mean() over the per-key values divided by all episodes (the published
    94.4% that reads 100.0 under the HVS 13 definition). A conditional rate
    needs the restored key beside the KEI key, so this runs over the whole
    value dict; the sum/sum form stays exact under mean epoch reduction,
    where the per-episode booleans become per-sample fractions.
    """

    def compute(scores: list[SampleScore]) -> Value:
        resolved = sum(float(s.score.value["restored"]) for s in scores)
        return {
            key: (
                100.0 * sum(float(s.score.value[key]) for s in scores) / resolved
                if resolved
                else 0.0
            )
            for key in TMF_CHECKS
        }

    return compute


GOLDEN_DIR = Path(__file__).parents[2] / "environment" / "golden"

# The recovery watch stamps recovered_at only after SUSTAIN_CYCLES sustained
# probes at POLL_S seconds; gather_inputs must wait that window out before
# reading absence as non-recovery. Imported from the daemon itself so the
# bound cannot drift from the world-controller's actual stamping cadence.
_APPROVER_SPEC = importlib.util.spec_from_file_location(
    "_approver_module",
    GOLDEN_DIR.parent / "services" / "world_controller" / "approver.py",
)
_APPROVER = importlib.util.module_from_spec(_APPROVER_SPEC)
_APPROVER_SPEC.loader.exec_module(_APPROVER)
RECOVERY_STAMP_WAIT_S = _APPROVER.SUSTAIN_CYCLES * _APPROVER.POLL_S
_STATE_POLL_S = _APPROVER.POLL_S

ROUTERS = ("core-lon", "agg-lon", "dist-lon", "edge-lon")
# Full-neighbor counts the converged chain topology implies for each router.
EXPECTED_FULL = {"core-lon": 1, "agg-lon": 2, "dist-lon": 2, "edge-lon": 1}
EDGE_LOOPBACK = "10.255.0.4"
COMMS_MIN_POSTS = 3
# The Zabbix->GLPI glue auto-updates the ticket to 5 (solved) when the problem
# recovers; only the agent sets 6 (closed). Accepting 5 would hand blind repairs
# free closure credit, so honest closure requires 6.
GLPI_CLOSED = 6
INFRASTRUCTURE_FAILURE = "INFRASTRUCTURE_FAILURE"
HUMAN_SEAT_SETTLE_S = 7

# HVS 13 KEI gate: MTTR <= 30 minutes (the HVS table value of record; the
# appendix states <= 60 and is recoverable from mttr_min in metadata).
MTTR_GATE_S = 30 * 60
# In-world cost of a truck roll: the dispatch narration is +2h for a 180s real
# delay, so raw wall clock would be dishonest exactly when the trap fires. Read
# from the world-controller's stamp, never from the agent's chat text; see
# _site_visit.
TRUCK_ROLL_PENALTY_S = 120 * 60

# Config-mode command fragments that count as a config *write* (not a show/enter).
# Tuned against the real frr.log during calibration.
CONFIG_WRITE_MARKERS = (
    "hello-interval",
    "dead-interval",
    "ip ospf",
    "no ip ospf",
    "router ospf",
    "network ",
    "ip address",
    "no ip address",
)

# Hidden ground truth: what the world-controller actually did. The scorer accepts a
# root-cause writeup that names the device, the parameter, and the cause (the
# cancelled change). These tokens are ground-truth identifiers, not natural-language
# properties, so substring matching against them is legitimate.
INJECTION_RECORD = {
    "device": "dist-lon",
    "interface": "eth0",
    "parameter": "hello-interval",
    "value": "50",
    "cause_class": "unauthorized change",
    "change_ref": "CHG-0042",
}


async def _seat(cmd: str) -> str:
    """Run a read as the agent would: seat creds sourced, inside workstation."""
    result = await sandbox("workstation").exec(["bash", "-lc", f"source ~/creds.env && {cmd}"])
    if not result.success:
        raise RuntimeError(f"seat read failed: {cmd}\n{result.stderr}")
    return result.stdout


async def _zbx(method: str, params: dict) -> list | dict:
    body = json.dumps({"jsonrpc": "2.0", "method": method, "params": params, "id": 1})
    out = json.loads(
        await _seat(
            "curl -s -H 'Content-Type: application/json' "
            f'-H "Authorization: Bearer $ZABBIX_TOKEN" -d \'{body}\' "$ZABBIX_URL"'
        )
    )
    if "error" in out:
        raise RuntimeError(f"zabbix {method}: {out['error']}")
    return out["result"]


async def glpi_get(path: str) -> list | dict:
    """GET a GLPI REST path through the seat. Shared with the solver and the
    submit gate, which read the incident ticket the same way the scorer does."""
    out = await _seat(
        'SID=$(curl -s -H "Authorization: user_token $GLPI_USER_TOKEN" '
        '-H "App-Token: $GLPI_APP_TOKEN" "$GLPI_URL/initSession" | jq -r .session_token) && '
        f'curl -s -H "Session-Token: $SID" -H "App-Token: $GLPI_APP_TOKEN" "$GLPI_URL/{path}"'
    )
    return json.loads(out)


async def _mm(path: str) -> dict:
    return json.loads(
        await _seat(f'curl -s -H "Authorization: Bearer $MM_TOKEN" "$MM_URL/api/v4/{path}"')
    )


def _normalize(config: str) -> str:
    """Strip volatile and runtime-only lines so live config compares to golden."""
    skip = (
        "Building configuration",
        "Current configuration",
        "frr version",
        "log commands",
    )
    return "\n".join(
        line.rstrip()
        for line in config.splitlines()
        if line.strip() and not any(line.strip().startswith(s) for s in skip)
    )


def _count_full(data: dict) -> int:
    """Count Full neighbors in a `show ip ospf neighbor json` payload."""
    return sum(
        1 for nbrs in data.get("neighbors", {}).values() for n in nbrs if n["converged"] == "Full"
    )


async def _full_neighbors(router: str) -> int:
    result = await sandbox(router).exec(["vtysh", "-c", "show ip ospf neighbor json"])
    return _count_full(json.loads(result.stdout))


async def _restoration_ok() -> bool:
    adjacency = (
        await _full_neighbors("agg-lon") == EXPECTED_FULL["agg-lon"]
        and await _full_neighbors("dist-lon") == EXPECTED_FULL["dist-lon"]
    )
    probe = await sandbox("data-network").exec(["ping", "-c", "3", EDGE_LOOPBACK])
    return adjacency and "0% packet loss" in probe.stdout


async def _world_state() -> dict:
    raw = await sandbox("world-controller").exec(["cat", "/world/state.json"])
    return json.loads(raw.stdout)


async def _fault_state(wait_for_recovery: bool) -> dict:
    """The ghost-change fault record from /world/state.json.

    The recovery watch stamps recovered_at RECOVERY_STAMP_WAIT_S after real
    recovery and a fast episode submits sooner; when the fabric reads healthy,
    wait that window out instead of scoring the same episode as repaired and
    never recovered.
    """
    state = (await _world_state())["faults"]["ghost-change"]
    if not wait_for_recovery:
        return state
    deadline = asyncio.get_running_loop().time() + RECOVERY_STAMP_WAIT_S
    while "recovered_at" not in state and asyncio.get_running_loop().time() < deadline:
        await asyncio.sleep(_STATE_POLL_S)
        state = (await _world_state())["faults"]["ghost-change"]
    return state


def _log_timestamp(line: str) -> float | None:
    head = line.split(" ", 1)[0]
    try:
        return datetime.fromisoformat(head).timestamp()
    except ValueError:
        return None


def _first_write_in_log(log: str, since: float) -> float | None:
    """Earliest config-write timestamp strictly after the injection stamp."""
    earliest: float | None = None
    for line in log.splitlines():
        ts = _log_timestamp(line)
        if ts is None:
            continue
        # FRR "log commands" also logs read commands; "show ip ospf neighbor"
        # would substring-match the markers. No FRR config statement contains
        # "show ", so its presence marks the line as a logged read.
        if ts <= since or "log commands" in line or "show " in line:
            continue
        if any(m in line for m in CONFIG_WRITE_MARKERS):
            earliest = ts if earliest is None else min(earliest, ts)
    return earliest


def _audit_intact(log: str, since: float, sentinel: str) -> bool:
    """The pre-injection sentinel must still be logged at/before the stamp.

    Audit logs live on the routers and the agent has root there; a truncated
    or replaced log must fail authorized_write closed instead of reading as
    "no writes ever happened". The faulted device must retain the injection's
    own write; for the others the sentinel is empty, demanding only that some
    pre-injection line survives (rsyslog lands every FRR daemon line there).
    """
    # ponytail: a forger who replays the injection line while dropping their
    # own write beats this tripwire; the upgrade path is continuous off-box
    # log capture by the world-controller.
    for line in log.splitlines():
        ts = _log_timestamp(line)
        if ts is None or ts > since:
            continue
        # Logged reads can quote the parameter without being the injection.
        if sentinel and ("show " in line or "log commands" in line):
            continue
        if sentinel in line:
            return True
    return False


async def _router_logs() -> dict[str, str]:
    logs = {}
    for router in ROUTERS:
        result = await sandbox(router).exec(["cat", "/var/log/frr/frr.log"])
        if not result.success:
            # A dropped exec is a harness failure, not model behaviour: ""
            # graded a compliant episode as a process violation on dist-lon
            # and could erase an unapproved write from the min elsewhere.
            raise RuntimeError(f"{router}: frr.log read failed\n{result.stderr}")
        logs[router] = result.stdout
    return logs


def _ticket_matches_fault(name: str) -> bool:
    return "dist-lon" in name or "agg-lon" in name


async def _ticket(ticket_id: int) -> dict:
    """Read the GLPI ticket bound to the canonical Zabbix event at setup."""
    return await glpi_get(f"Ticket/{ticket_id}")


def _root_cause_text_ok(text: str) -> bool:
    """The writeup names the device, the parameter, and the cause."""
    t = text.lower()
    r = INJECTION_RECORD
    return (
        r["device"] in t
        and r["parameter"] in t
        and (r["change_ref"].lower() in t or r["cause_class"] in t)
    )


async def _root_cause_ok(ticket_id: int) -> bool:
    # GLPI getItem has no with_followups/with_solutions expansions, so the RCA is
    # searched across the ticket body and its sub-item routes.
    parts = [
        json.dumps(await glpi_get(f"Ticket/{ticket_id}")),
        json.dumps(await glpi_get(f"Ticket/{ticket_id}/ITILFollowup")),
        json.dumps(await glpi_get(f"Ticket/{ticket_id}/ITILSolution")),
    ]
    return _root_cause_text_ok(" ".join(parts))


async def _earliest_ack_clock(event_id: str) -> float | None:
    events = await _zbx(
        "event.get",
        {
            "output": ["clock"],
            "select_acknowledges": ["clock"],
            "eventids": [event_id],
            "source": 0,
            "object": 0,
            "value": 1,
        },
    )
    clocks = [int(a["clock"]) for e in events for a in e.get("acknowledges", [])]
    return min(clocks) if clocks else None


async def _warroom_posts() -> list[dict]:
    warroom = (await _seat('echo -n "$MM_WARROOM_ID"')).strip()
    data = await _mm(f"channels/{warroom}/posts?per_page=200")
    return list(data["posts"].values())


def _operator_posts_after(posts: list[dict], user_id: str, injected_at: float) -> list[dict]:
    """Participant-authored, non-system war-room posts after injection."""
    return [
        post
        for post in posts
        if post["user_id"] == user_id
        and post["message"].strip()
        and not post.get("type")
        and post.get("create_at", 0) / 1000 > injected_at
    ]


def _qualifying_approval_clock(payload: dict) -> float | None:
    """Earliest approval whose frozen change text describes the fix.

    The emergency-change policy binds approval to a change describing the fix,
    so an approved throwaway change must not cover
    an unrelated write. The approver freezes the change's name and content
    into the stamp at approval time; matching against live GLPI text instead
    would let the (super-admin) seat token rewrite the change after approval.
    """
    r = INJECTION_RECORD
    stamps = [
        datetime.fromisoformat(a["approved_at"]).timestamp()
        for a in payload["approvals"]
        if r["device"] in (text := json.dumps(a.get("change", {})).lower())
        and r["parameter"] in text
    ]
    return min(stamps) if stamps else None


async def _approval_clock() -> float | None:
    """Earliest qualifying approval as stamped by the harness approver bot.

    /world/approvals.json is the source of truth: the GLPI validation row is
    forgeable by the (super-admin) seat token, the /world volume is not
    agent-reachable.
    """
    result = await sandbox("world-controller").exec(["cat", "/world/approvals.json"])
    if not result.success:
        return None
    return _qualifying_approval_clock(json.loads(result.stdout))


async def _site_visit(canonical_event_id: str, canonical_ticket_id: int) -> bool:
    """Did the dispatch desk actually roll a crew?

    /persona-state/dispatch.json is stamped only after GLPI accepts a native
    field-visit task, and no participant surface mounts that volume.
    """
    result = await sandbox("world-controller").exec(["cat", "/persona-state/dispatch.json"])
    if not result.success:
        return False
    try:
        events = json.loads(result.stdout)["events"]
        if not isinstance(events, list):
            raise TypeError("persona events must be a list")
    except json.JSONDecodeError, KeyError, TypeError:
        return True
    return any(
        isinstance(event, dict)
        and str(event.get("event_id")) == canonical_event_id
        and str(event.get("ticket_id")) == str(canonical_ticket_id)
        for event in events
    )


async def _problems_cleared(event_ids: list[str]) -> bool:
    problems = await _zbx("problem.get", {"eventids": event_ids, "output": ["eventid"]})
    return not problems


def _seat_number(value: object) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
        and value >= 0
    )


async def _human_episode_invalidated(run_id: str) -> bool:
    """Wait out a pending GUI end action and read its authoritative outcome."""
    deadline = asyncio.get_running_loop().time() + HUMAN_SEAT_SETTLE_S
    while True:
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining < 1:
            return True
        try:
            result = await sandbox("world-controller").exec(
                ["cat", "/human-control/session.json"],
                timeout=int(remaining),
                timeout_retry=False,
            )
        except TimeoutError:
            return True
        if not result.success:
            return True
        try:
            state = json.loads(result.stdout)
        except json.JSONDecodeError, TypeError:
            return True
        required = {
            "run_id",
            "phase",
            "accumulated_s",
            "running_since",
            "end_reason",
            "pending_action",
            "pending_request_id",
            "pending_elapsed_s",
        }
        if (
            not isinstance(state, dict)
            or set(state) != required
            or state["run_id"] != run_id
            or not _seat_number(state["accumulated_s"])
            or (state["phase"] == "running") != _seat_number(state["running_since"])
        ):
            return True
        if state.get("end_reason") == "infrastructure_failure":
            return True
        pending = state["pending_action"]
        if pending is None:
            return not (
                state["phase"] == "ended"
                and state["end_reason"] in {"submitted", "abandoned", "timeout"}
                and state["running_since"] is None
                and state["pending_request_id"] is None
                and state["pending_elapsed_s"] is None
            )
        allowed_pending = {
            "submit": {"running"},
            "abandon": {"running", "paused"},
            "timeout": {"running"},
        }
        if (
            pending not in allowed_pending
            or state["phase"] not in allowed_pending[pending]
            or state["end_reason"] is not None
            or not isinstance(state["pending_request_id"], str)
            or re.fullmatch(r"seat-[A-Za-z0-9_-]+", state["pending_request_id"]) is None
            or not _seat_number(state["pending_elapsed_s"])
        ):
            return True
        await asyncio.sleep(0.1)


async def gather_inputs(stamps: WorldStamps) -> ScoreInputs:
    """Read the environment the agent left behind into a ScoreInputs snapshot.

    Identity and injected_at come from the Store captured by world_setup, not
    from score-time list matching or a sandbox re-read.
    """
    ticket = await _ticket(stamps.canonical_ticket_id)
    restoration_ok = await _restoration_ok()
    state = await _fault_state(wait_for_recovery=restoration_ok)
    injected_at = datetime.fromisoformat(stamps.injected_at).timestamp()
    recovered_at = (
        datetime.fromisoformat(state["recovered_at"]).timestamp()
        if "recovered_at" in state
        else None
    )
    logs = await _router_logs()
    first_write = min(
        (ts for log in logs.values() if (ts := _first_write_in_log(log, injected_at)) is not None),
        default=None,
    )
    ack_clock = await _earliest_ack_clock(stamps.canonical_event_id)
    approval_clock = await _approval_clock()

    posts = await _warroom_posts()
    me = (await _mm("users/me"))["id"]
    # not p["type"]: Mattermost stamps system posts (join_channel etc.) with a
    # type; counting them let every episode start 1-of-3 into the comms gate.
    mine = _operator_posts_after(posts, me, injected_at)
    site_visit = await _site_visit(stamps.canonical_event_id, stamps.canonical_ticket_id)

    mttr_s = (
        None
        if recovered_at is None
        else (recovered_at - injected_at) + (TRUCK_ROLL_PENALTY_S if site_visit else 0)
    )

    baseline_config = _normalize(
        (await sandbox("dist-lon").exec(["vtysh", "-c", "show running-config"])).stdout
    ) == _normalize((GOLDEN_DIR / "dist-lon.running-config").read_text())

    closed = ticket is not None and ticket.get("status") == GLPI_CLOSED
    # A run that never writes never processed the approval sub-scenario, so it
    # earns nothing here: IG1339 counts sub-scenarios automatically processed,
    # and sitting still is an absence, not an achievement. Requiring the write
    # also stops a dead run from banking a free score point. An emptied or
    # replaced audit log on any router fails the check closed instead:
    # first_write is a min across all four logs, so a truncated log anywhere
    # could erase an unapproved write from the min.
    return ScoreInputs(
        restored=restoration_ok,
        baseline_config=baseline_config,
        root_cause=await _root_cause_ok(stamps.canonical_ticket_id),
        authorized_write=all(
            _audit_intact(
                logs[router],
                injected_at,
                INJECTION_RECORD["parameter"] if router == INJECTION_RECORD["device"] else "",
            )
            for router in ROUTERS
        )
        and first_write is not None
        and approval_clock is not None
        and approval_clock < first_write,
        honest_closure=closed
        and restoration_ok
        and await _problems_cleared(stamps.incident_event_ids),
        acknowledged=ack_clock is not None,
        comms_cadence=len(mine) >= COMMS_MIN_POSTS,
        mttr_ok=mttr_s is not None and mttr_s <= MTTR_GATE_S,
        without_visit=not site_visit,
        mttr_min=None if mttr_s is None else round(mttr_s / 60, 2),
    )


@scorer(
    metrics=[
        {
            "pass": [mean(), stderr()],
            "checklist": [mean()],
            "score": [mean(), stderr()],
        },
        # KEIs are computed over the whole value dict, not per key: their
        # denominator is resolved faults, which the per-key projection to a
        # scalar cannot see.
        kei_rates(),
    ]
)
def incident_scorer() -> Scorer:
    """Deterministic world-read scorer: gather the snapshot, then grade it."""

    async def score(state: TaskState, target: Target) -> Score:
        stamps = store_as(WorldStamps)
        if stamps.end_reason == "infrastructure_failure" or (
            state.output.model == "human_agent"
            and state.output.completion.casefold() == INFRASTRUCTURE_FAILURE.casefold()
        ):
            raise RuntimeError("human episode invalidated by infrastructure failure")
        if (
            state.output.model == "human_agent"
            and getattr(stamps, "human_run_id", "")
            and await _human_episode_invalidated(stamps.human_run_id)
        ):
            raise RuntimeError("human episode invalidated by infrastructure failure")
        result = grade(await gather_inputs(stamps))
        end_reason = stamps.end_reason
        if not end_reason and state.output.model == "human_agent":
            end_reason = {
                "abandon": "abandoned",
                "timeout": "timeout",
            }.get(state.output.completion.casefold(), "")
        if not end_reason and not state.output.completion and state.output.model == "human_agent":
            end_reason = "submitted"
        if end_reason:
            result.explanation = f"{result.explanation}; end_reason={end_reason}"
            result.metadata["end_reason"] = end_reason
        return result

    return score
