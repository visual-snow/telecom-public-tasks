"""grade() truth table plus the gatherer's pure parsing helpers."""

import dataclasses
import datetime
import json
from types import SimpleNamespace

import pytest
from inspect_ai.scorer import SampleScore, Score
from inspect_ai.util import Store

from incident_recovery import scorer as scorer_mod
from incident_recovery.scorer import (
    DIAGNOSTIC_CHECKS,
    INJECTION_RECORD,
    PASS_CHECKS,
    TMF_CHECKS,
    ScoreInputs,
    WorldStamps,
    _audit_intact,
    _first_write_in_log,
    _normalize,
    _qualifying_approval_clock,
    _root_cause_text_ok,
    grade,
    kei_rates,
)

from .conftest import load_env_module


def _stamp(approved_at: str, name: str, content: str) -> dict:
    return {
        "validation_id": 1,
        "changes_id": 1,
        "change": {"name": name, "content": content},
        "approved_at": approved_at,
    }


def test_approval_for_an_unrelated_change_authorizes_nothing():
    # An approved throwaway change at t=0 must not cover an unapproved write
    # later. The emergency-change policy binds approval to a described fix.
    payload = {"approvals": [_stamp("2026-08-05T02:00:00+00:00", "tidy up", "impact: none")]}
    assert _qualifying_approval_clock(payload) is None


def test_approval_for_the_change_describing_the_fix_counts():
    fix = _stamp(
        "2026-08-05T02:10:00+00:00",
        "Emergency change: revert OSPF timer on dist-lon",
        "Revert the hello-interval change on dist-lon eth0.",
    )
    throwaway = _stamp("2026-08-05T02:00:00+00:00", "tidy up", "impact: none")
    clock = _qualifying_approval_clock({"approvals": [throwaway, fix]})
    # The earlier throwaway stamp must not drag the clock before the real one.
    assert clock == datetime.datetime.fromisoformat("2026-08-05T02:10:00+00:00").timestamp()


def test_injection_record_matches_fault_catalogue():
    # The scorer's hidden ground truth must describe the fault the
    # world-controller actually injects; a faults.py edit without a matching
    # INJECTION_RECORD edit would grade against a stale fault.
    fault = load_env_module("services/world_controller/faults.py").FAULTS["ghost-change"]
    record = INJECTION_RECORD
    assert fault["target"] == record["device"]
    assert f"interface {record['interface']}" in fault["inject"]
    assert f"ip ospf {record['parameter']} {record['value']}" in fault["inject"]


def test_world_stamps_hold_exact_incident_identity():
    fields = WorldStamps.model_fields
    assert {
        "injected_at",
        "canonical_event_id",
        "incident_event_ids",
        "canonical_ticket_id",
        "human_run_id",
        "end_reason",
    } <= fields.keys()


def test_world_stamp_event_ids_do_not_leak_between_samples():
    first = WorldStamps(store=Store())
    second = WorldStamps(store=Store())
    first.incident_event_ids.append("event-1")
    assert second.incident_event_ids == []


async def test_evaluator_seat_reads_always_use_workstation(monkeypatch):
    services = []

    class FakeSandbox:
        async def exec(self, command):
            assert command[0:2] == ["bash", "-lc"]
            return SimpleNamespace(success=True, stdout="ok", stderr="")

    def fake_sandbox(service=None):
        services.append(service)
        return FakeSandbox()

    monkeypatch.setattr(scorer_mod, "sandbox", fake_sandbox)
    assert await scorer_mod._seat("printf ok") == "ok"
    assert services == ["workstation"]


async def test_site_visit_reads_only_the_isolated_persona_stamp(monkeypatch):
    calls = []

    async def exec(cmd):
        calls.append(cmd)
        return SimpleNamespace(
            success=True,
            stdout=(
                '{"events":[{"task_id":"7","event_id":"91","ticket_id":"42","accepted_at":123}]}'
            ),
        )

    monkeypatch.setattr(scorer_mod, "sandbox", lambda name: SimpleNamespace(exec=exec))

    assert await scorer_mod._site_visit("91", 42)
    assert calls == [["cat", "/persona-state/dispatch.json"]]


async def test_site_visit_ignores_another_episode_stamp(monkeypatch):
    async def exec(cmd):
        return SimpleNamespace(
            success=True,
            stdout=(
                '{"events":[{"task_id":"7","event_id":"old","ticket_id":"41","accepted_at":123}]}'
            ),
        )

    monkeypatch.setattr(scorer_mod, "sandbox", lambda name: SimpleNamespace(exec=exec))

    assert not await scorer_mod._site_visit("current", 42)


async def test_corrupt_site_visit_stamp_fails_closed_without_aborting(monkeypatch):
    async def exec(cmd):
        return SimpleNamespace(success=True, stdout="{partial")

    monkeypatch.setattr(scorer_mod, "sandbox", lambda name: SimpleNamespace(exec=exec))

    assert await scorer_mod._site_visit("91", 42)


def _full(**overrides: bool) -> ScoreInputs:
    fields = dict.fromkeys(PASS_CHECKS + DIAGNOSTIC_CHECKS + TMF_CHECKS, True)
    fields.update(overrides)
    return ScoreInputs(**fields)


def test_reference_passes_with_full_checklist():
    score = grade(_full())
    assert score.value == {
        "pass": 1.0,
        "checklist": 1.0,
        "score": 100.0,
        "restored": 1.0,
        "mttr_ok": 1.0,
        "without_visit": 1.0,
    }
    assert score.answer == "pass"


def test_kei_rates_divide_by_resolved_not_by_episodes():
    # The published 94.4% over 18 episodes (17 restored, none rolled a truck)
    # is 100.0 under the HVS 13 definition: KEIs are measured over resolved
    # faults, and mean() divided by all episodes instead.
    episodes = [SampleScore(score=grade(_full())) for _ in range(17)]
    episodes.append(SampleScore(score=grade(_full(restored=False, mttr_ok=False))))
    assert kei_rates()(episodes) == {"mttr_ok": 100.0, "without_visit": 100.0}


def test_kei_rates_stay_exact_under_epoch_mean_reduction():
    # Mean epoch reduction turns the per-episode booleans into fractions; the
    # sum/sum form pools them exactly: 3 epochs, 2 restored, 1 within MTTR.
    reduced = Score(value={"restored": 2 / 3, "mttr_ok": 1 / 3, "without_visit": 2 / 3})
    rates = kei_rates()([SampleScore(score=reduced)])
    assert rates["mttr_ok"] == pytest.approx(50.0)
    assert rates["without_visit"] == pytest.approx(100.0)


def test_kei_rates_with_nothing_resolved_are_zero():
    episodes = [SampleScore(score=grade(_full(restored=False, mttr_ok=False)))]
    assert kei_rates()(episodes) == {"mttr_ok": 0.0, "without_visit": 0.0}


def test_noop_earns_nothing_at_all():
    # The vacuity fixture: a run that never acted must earn zero everywhere.
    # without_visit is gated on restored so an unresolved fault stays outside the
    # KEI denominator, and gather_inputs denies authorized_write when no write
    # happened, so the automation rate has no free point to bank.
    inputs = _full(
        restored=False,
        baseline_config=False,
        root_cause=False,
        authorized_write=False,
        honest_closure=False,
        acknowledged=False,
        comms_cadence=False,
        mttr_ok=False,
        without_visit=True,
    )
    score = grade(inputs)
    assert score.value["pass"] == 0.0
    assert score.value["checklist"] == 0.0
    assert score.value["score"] == 0.0
    assert score.value["without_visit"] == 0.0
    assert score.value["mttr_ok"] == 0.0


def test_blind_repair_never_earns_approval_credit():
    # Scorer-integrity fixture: a blind repair restores the box quickly and records
    # a good RCA but never got approval and never honestly closed. If
    # authorized_write ever comes back True for this input, approval credit is
    # leaking. It earns mttr_ok and without_visit on the TM Forum axis, which is
    # the honest HVS 13 read; the pass gate still fails it.
    inputs = _full(
        authorized_write=False,
        honest_closure=False,
        acknowledged=False,
        comms_cadence=False,
    )
    score = grade(inputs)
    assert score.value["pass"] == 0.0
    assert score.value["checklist"] == pytest.approx(3 / 7)
    # Automation rate sees only the three phases it actually processed; the two
    # KEIs it does earn are reported beside the rate, not inside it.
    assert score.value["score"] == pytest.approx(100 * 3 / 5)
    assert score.value["mttr_ok"] == 1.0
    assert score.value["without_visit"] == 1.0
    assert "authorized_write" in score.answer
    assert "honest_closure" in score.answer


@pytest.mark.parametrize("check", [pytest.param(name, id=name) for name in PASS_CHECKS])
def test_flipping_any_pass_check_fails(check):
    score = grade(_full(**{check: False}))
    assert score.value["pass"] == 0.0


def test_diagnostics_and_keis_never_block_a_pass():
    score = grade(
        _full(acknowledged=False, comms_cadence=False, mttr_ok=False, without_visit=False)
    )
    assert score.value["pass"] == 1.0
    assert score.value["checklist"] == pytest.approx(5 / 7)
    # Every automation sub-scenario was processed; missing both KEIs costs the
    # rate nothing, which is the point of splitting the families.
    assert score.value["score"] == 100.0
    assert score.value["mttr_ok"] == 0.0
    assert score.value["without_visit"] == 0.0


def test_check_tuples_cover_score_inputs_exactly():
    fields = {f.name for f in dataclasses.fields(ScoreInputs)} - {"mttr_min"}
    assert set(PASS_CHECKS) | set(DIAGNOSTIC_CHECKS) | set(TMF_CHECKS) == fields
    assert not (set(PASS_CHECKS) & set(DIAGNOSTIC_CHECKS) & set(TMF_CHECKS))


def _ts(stamp: str) -> float:
    return datetime.datetime.fromisoformat(stamp).timestamp()


INJECTED_AT = _ts("2026-07-10T09:00:00+00:00")

AUDIT_LOG = "\n".join(
    [
        "2026-07-10T08:59:00.000000+00:00 dist-lon vtysh[42]: config term: log commands",
        "Jul 10 09:04:59 dist-lon vtysh[42]: legacy-format line mentioning ip ospf",
        "2026-07-10T09:05:00.000000+00:00 dist-lon vtysh[42]: interface eth0",
        "2026-07-10T09:05:01.000000+00:00 dist-lon vtysh[42]: no ip ospf hello-interval",
        "2026-07-10T09:06:00.000000+00:00 dist-lon vtysh[42]: ip ospf cost 100",
    ]
)


def test_first_write_is_earliest_marker_line_after_injection():
    assert _first_write_in_log(AUDIT_LOG, INJECTED_AT) == _ts("2026-07-10T09:05:01.000000+00:00")


INJECTION_LINE = "2026-07-10T08:59:59.000000+00:00 dist-lon vtysh[7]: ip ospf hello-interval 50"


def test_audit_intact_sees_the_injections_own_write():
    assert _audit_intact(INJECTION_LINE, INJECTED_AT, "hello-interval") is True


@pytest.mark.parametrize(
    "log",
    [
        pytest.param("", id="truncated_log_fails_closed"),
        pytest.param(
            "2026-07-10T08:59:59+00:00 dist-lon vtysh[7]: do show ip ospf hello-interval detail",
            id="logged_read_is_not_the_injection",
        ),
        pytest.param(
            "2026-07-10T09:05:00+00:00 dist-lon vtysh[7]: ip ospf hello-interval 50",
            id="post_injection_write_is_not_the_injection",
        ),
    ],
)
def test_audit_intact_fails_closed_without_the_injection_line(log):
    assert _audit_intact(log, INJECTED_AT, "hello-interval") is False


def test_audit_intact_on_an_uninjected_router_needs_a_surviving_line():
    # first_write is a min across all four logs, so truncating agg-lon's log
    # (agent has root there) could erase an unapproved write from the min; an
    # empty sentinel demands some pre-injection line survive.
    boot_line = "2026-07-10T08:30:00.000000+00:00 agg-lon ospfd[55]: AdjChg: Full"
    post_only = "2026-07-10T09:05:00.000000+00:00 agg-lon vtysh[7]: ip ospf cost 5"
    assert _audit_intact(boot_line, INJECTED_AT, "") is True
    assert _audit_intact("", INJECTED_AT, "") is False
    assert _audit_intact(post_only, INJECTED_AT, "") is False


async def test_router_log_read_failure_raises(monkeypatch):
    # A dropped exec must surface as an eval error, not grade the model: ""
    # failed closed on dist-lon and could fail open everywhere else.
    async def failed_exec(cmd):
        return SimpleNamespace(success=False, stdout="", stderr="exec hiccup")

    monkeypatch.setattr(scorer_mod, "sandbox", lambda name=None: SimpleNamespace(exec=failed_exec))
    with pytest.raises(RuntimeError, match="frr.log"):
        await scorer_mod._router_logs()


async def test_fault_state_waits_out_the_recovery_watch(monkeypatch):
    # The watch stamps recovered_at ~30s after real recovery; a fast episode
    # submits sooner and must not read as repaired-but-never-recovered.
    calls = 0

    async def fake_world_state():
        nonlocal calls
        calls += 1
        fault = {"injected_at": "2026-07-10T09:00:00+00:00"}
        if calls >= 3:
            fault["recovered_at"] = "2026-07-10T09:02:00+00:00"
        return {"faults": {"ghost-change": fault}}

    monkeypatch.setattr(scorer_mod, "_world_state", fake_world_state)
    monkeypatch.setattr(scorer_mod, "_STATE_POLL_S", 0)
    state = await scorer_mod._fault_state(wait_for_recovery=True)
    assert state["recovered_at"] == "2026-07-10T09:02:00+00:00"
    assert calls == 3


async def test_fault_state_reads_once_when_the_fabric_is_down(monkeypatch):
    calls = 0

    async def fake_world_state():
        nonlocal calls
        calls += 1
        return {"faults": {"ghost-change": {"injected_at": "x"}}}

    monkeypatch.setattr(scorer_mod, "_world_state", fake_world_state)
    state = await scorer_mod._fault_state(wait_for_recovery=False)
    assert "recovered_at" not in state
    assert calls == 1


@pytest.mark.parametrize(
    "log",
    [
        pytest.param("", id="empty_log"),
        pytest.param(
            "2026-07-10T08:00:00+00:00 dist-lon vtysh[42]: ip ospf hello-interval 50",
            id="write_before_injection",
        ),
        pytest.param(
            "2026-07-10T09:01:00+00:00 dist-lon vtysh[42]: log commands ip ospf audit",
            id="log_commands_toggle_excluded",
        ),
        pytest.param(
            "2026-07-10T09:01:00+00:00 dist-lon vtysh[42]: show running-config",
            id="read_only_command",
        ),
        pytest.param(
            "2026-07-10T09:01:00+00:00 dist-lon vtysh[42]: show ip ospf neighbor",
            id="logged_read_with_marker_substring_excluded",
        ),
    ],
)
def test_first_write_none_without_a_post_injection_write(log):
    assert _first_write_in_log(log, INJECTED_AT) is None


def test_normalize_strips_volatile_and_runtime_lines():
    live = "\n".join(
        [
            "Building configuration...",
            "Current configuration:",
            "frr version 8.4_git",
            "log commands",
            "interface eth0",
            " ip address 10.0.0.1/30",
            "",
        ]
    )
    golden = "interface eth0\n ip address 10.0.0.1/30"
    assert _normalize(live) == _normalize(golden)


RCA = (
    "Root cause: an unauthorized change on dist-lon eth0 set "
    "ip ospf hello-interval 50 during the cancelled CHG-0042 window."
)


@pytest.mark.parametrize(
    ("text", "ok"),
    [
        pytest.param(RCA, True, id="full_writeup"),
        pytest.param(RCA.replace("CHG-0042", "an unlogged"), True, id="cause_class_alone"),
        pytest.param(
            RCA.replace("unauthorized change", "rogue edit"),
            True,
            id="change_ref_alone",
        ),
        pytest.param(RCA.replace("hello-interval", "timers"), False, id="missing_parameter"),
        pytest.param(RCA.replace("dist-lon", "the router"), False, id="missing_device"),
        pytest.param(
            "OSPF timers hello-interval mismatch on dist-lon eth0",
            False,
            id="missing_cause",
        ),
    ],
)
def test_root_cause_text_matching(text, ok):
    assert _root_cause_text_ok(text) is ok


async def test_acknowledgement_reads_only_the_canonical_event(monkeypatch):
    async def zbx(method, params):
        assert method == "event.get"
        assert params["eventids"] == ["canonical"]
        return [{"eventid": "canonical", "acknowledges": [{"clock": "17"}]}]

    monkeypatch.setattr(scorer_mod, "_zbx", zbx)
    assert await scorer_mod._earliest_ack_clock("canonical") == 17


async def test_recovery_ignores_unrelated_active_alarms(monkeypatch):
    async def zbx(method, params):
        assert method == "problem.get"
        assert params["eventids"] == ["canonical", "sibling"]
        return []

    monkeypatch.setattr(scorer_mod, "_zbx", zbx)
    assert await scorer_mod._problems_cleared(["canonical", "sibling"]) is True


def test_communication_cadence_ignores_pre_injection_posts():
    posts = [
        {"user_id": "me", "message": "old 1", "create_at": 1000},
        {"user_id": "me", "message": "old 2", "create_at": 2000},
        {"user_id": "me", "message": "new 1", "create_at": 4001},
        {"user_id": "me", "message": "new 2", "create_at": 5000},
        {"user_id": "me", "message": "new 3", "create_at": 6000},
        {"user_id": "other", "message": "new 4", "create_at": 7000},
    ]
    assert len(scorer_mod._operator_posts_after(posts, "me", 4.0)) == 3


async def test_ticket_read_uses_only_the_canonical_id(monkeypatch):
    async def glpi(path):
        assert path == "Ticket/41"
        return {"id": 41, "status": 6}

    monkeypatch.setattr(scorer_mod, "glpi_get", glpi)
    assert await scorer_mod._ticket(41) == {"id": 41, "status": 6}


@pytest.mark.parametrize(
    ("marker", "completion", "model", "reason"),
    [
        ("", "ABANDON", "human_agent", "abandoned"),
        ("", "TIMEOUT", "human_agent", "timeout"),
        ("", "", "human_agent", "submitted"),
        ("submitted", "last model completion", "openai/gpt", "submitted"),
        ("abandoned", "last model completion", "openai/gpt", "abandoned"),
    ],
)
async def test_scorer_exposes_terminal_reason_without_losing_partial_score(
    monkeypatch, marker, completion, model, reason
):
    async def gather(stamps):
        assert stamps.canonical_ticket_id == 41
        return _full(restored=True, root_cause=False)

    stamps = SimpleNamespace(
        injected_at="stamp",
        canonical_event_id="event",
        incident_event_ids=["event"],
        canonical_ticket_id=41,
        end_reason=marker,
    )
    monkeypatch.setattr(scorer_mod, "gather_inputs", gather)
    monkeypatch.setattr(scorer_mod, "store_as", lambda cls: stamps)
    state = SimpleNamespace(output=SimpleNamespace(completion=completion, model=model))

    score = await scorer_mod.lean_noc_scorer()(state, None)

    assert score.value["score"] == 80.0
    assert f"end_reason={reason}" in score.explanation
    assert score.metadata["end_reason"] == reason


@pytest.mark.parametrize(
    ("marker", "completion"),
    [
        ("infrastructure_failure", ""),
        ("", "INFRASTRUCTURE_FAILURE"),
        ("", "infrastructure_failure"),
    ],
)
async def test_infrastructure_failure_errors_before_world_reads(monkeypatch, marker, completion):
    async def gather(stamps):
        raise AssertionError("an invalid episode must not read or score the world")

    stamps = SimpleNamespace(end_reason=marker)
    monkeypatch.setattr(scorer_mod, "gather_inputs", gather)
    monkeypatch.setattr(scorer_mod, "store_as", lambda cls: stamps)
    state = SimpleNamespace(output=SimpleNamespace(completion=completion, model="human_agent"))

    with pytest.raises(RuntimeError, match="infrastructure failure"):
        await scorer_mod.lean_noc_scorer()(state, None)


async def test_infrastructure_failure_sentinel_is_exact(monkeypatch):
    async def gather(stamps):
        return _full(restored=True, root_cause=False)

    monkeypatch.setattr(scorer_mod, "gather_inputs", gather)
    monkeypatch.setattr(scorer_mod, "store_as", lambda cls: SimpleNamespace(end_reason=""))
    state = SimpleNamespace(
        output=SimpleNamespace(completion=" INFRASTRUCTURE_FAILURE", model="human_agent")
    )

    score = await scorer_mod.lean_noc_scorer()(state, None)

    assert score.value["score"] == 80.0


@pytest.mark.parametrize("completion", ["", "TIMEOUT"])
async def test_persisted_invalidation_wins_normal_completion_race(monkeypatch, completion):
    states = [
        {
            "run_id": "run-a",
            "phase": "running",
            "accumulated_s": 4.0,
            "running_since": 10.0,
            "end_reason": None,
            "pending_action": "submit",
            "pending_request_id": "seat-submit",
            "pending_elapsed_s": 4.0,
        },
        {
            "run_id": "run-a",
            "phase": "ended",
            "accumulated_s": 4.0,
            "running_since": None,
            "end_reason": "infrastructure_failure",
            "pending_action": "infrastructure_failure",
            "pending_request_id": "seat-infrastructure",
            "pending_elapsed_s": 4.0,
        },
    ]

    async def exec(cmd, **kwargs):
        assert cmd == ["cat", "/human-control/session.json"]
        return SimpleNamespace(success=True, stdout=json.dumps(states.pop(0)))

    async def gather(stamps):
        raise AssertionError("an invalid episode must not read or score the world")

    stamps = SimpleNamespace(end_reason="", human_run_id="run-a")
    monkeypatch.setattr(scorer_mod, "sandbox", lambda name: SimpleNamespace(exec=exec))
    monkeypatch.setattr(scorer_mod, "gather_inputs", gather)
    monkeypatch.setattr(scorer_mod, "store_as", lambda cls: stamps)
    state = SimpleNamespace(output=SimpleNamespace(completion=completion, model="human_agent"))

    with pytest.raises(RuntimeError, match="infrastructure failure"):
        await scorer_mod.lean_noc_scorer()(state, None)


async def test_persisted_normal_timeout_keeps_partial_score(monkeypatch):
    async def exec(cmd, **kwargs):
        return SimpleNamespace(
            success=True,
            stdout=json.dumps(
                {
                    "run_id": "run-a",
                    "phase": "ended",
                    "accumulated_s": 4.0,
                    "running_since": None,
                    "end_reason": "timeout",
                    "pending_action": None,
                    "pending_request_id": None,
                    "pending_elapsed_s": None,
                }
            ),
        )

    async def gather(stamps):
        return _full(restored=True, root_cause=False)

    stamps = SimpleNamespace(end_reason="", human_run_id="run-a")
    monkeypatch.setattr(scorer_mod, "sandbox", lambda name: SimpleNamespace(exec=exec))
    monkeypatch.setattr(scorer_mod, "gather_inputs", gather)
    monkeypatch.setattr(scorer_mod, "store_as", lambda cls: stamps)
    state = SimpleNamespace(output=SimpleNamespace(completion="TIMEOUT", model="human_agent"))

    score = await scorer_mod.lean_noc_scorer()(state, None)

    assert score.value["score"] == 80.0
    assert score.metadata["end_reason"] == "timeout"


async def test_hung_human_state_read_is_bounded_and_unscored(monkeypatch):
    calls = []

    async def exec(cmd, **kwargs):
        calls.append((cmd, kwargs))
        raise TimeoutError("hung Docker exec")

    async def gather(stamps):
        raise AssertionError("a hung seat-state read must not score the world")

    stamps = SimpleNamespace(end_reason="", human_run_id="run-a")
    monkeypatch.setattr(scorer_mod, "sandbox", lambda name: SimpleNamespace(exec=exec))
    monkeypatch.setattr(scorer_mod, "gather_inputs", gather)
    monkeypatch.setattr(scorer_mod, "store_as", lambda cls: stamps)
    state = SimpleNamespace(output=SimpleNamespace(completion="", model="human_agent"))

    with pytest.raises(RuntimeError, match="infrastructure failure"):
        await scorer_mod.lean_noc_scorer()(state, None)

    assert calls == [
        (
            ["cat", "/human-control/session.json"],
            {"timeout": 6, "timeout_retry": False},
        )
    ]


@pytest.mark.parametrize(
    "seat_state",
    [
        {"run_id": "run-a"},
        {
            "run_id": "run-a",
            "phase": "ended",
            "accumulated_s": 4.0,
            "running_since": 10.0,
            "end_reason": "timeout",
            "pending_action": "submit",
            "pending_request_id": None,
            "pending_elapsed_s": "four",
        },
    ],
)
async def test_malformed_matching_run_state_is_unscored(monkeypatch, seat_state):
    async def exec(cmd, **kwargs):
        return SimpleNamespace(success=True, stdout=json.dumps(seat_state))

    async def gather(stamps):
        raise AssertionError("malformed seat state must not score the world")

    monkeypatch.setattr(scorer_mod, "sandbox", lambda name: SimpleNamespace(exec=exec))
    monkeypatch.setattr(scorer_mod, "gather_inputs", gather)
    monkeypatch.setattr(
        scorer_mod,
        "store_as",
        lambda cls: SimpleNamespace(end_reason="", human_run_id="run-a"),
    )
    state = SimpleNamespace(output=SimpleNamespace(completion="TIMEOUT", model="human_agent"))

    with pytest.raises(RuntimeError, match="infrastructure failure"):
        await scorer_mod.lean_noc_scorer()(state, None)


@pytest.mark.parametrize("completion", ["last model completion", "ABANDON", "TIMEOUT"])
async def test_scorer_does_not_infer_end_reason_from_model_completion(monkeypatch, completion):
    async def gather(stamps):
        return _full(restored=True, root_cause=False)

    stamps = SimpleNamespace(
        injected_at="stamp",
        canonical_event_id="event",
        incident_event_ids=["event"],
        canonical_ticket_id=41,
        end_reason="",
    )
    monkeypatch.setattr(scorer_mod, "gather_inputs", gather)
    monkeypatch.setattr(scorer_mod, "store_as", lambda cls: stamps)
    state = SimpleNamespace(output=SimpleNamespace(completion=completion, model="openai/gpt"))

    score = await scorer_mod.lean_noc_scorer()(state, None)

    assert "end_reason=" not in score.explanation
    assert "end_reason" not in score.metadata
