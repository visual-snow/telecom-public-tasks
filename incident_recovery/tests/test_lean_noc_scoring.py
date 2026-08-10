"""Calibration: reference passes; no-op and blind repair fail the pass bar."""

import pytest
from inspect_ai import eval as inspect_eval
from inspect_ai import task_with

from incident_recovery.reference import (
    BLIND_REPAIR,
    NOOP,
    REFERENCE_SOLUTION,
    scripted,
)
from incident_recovery.task import ghost_change

pytestmark = pytest.mark.slow


def _run(script: str):
    # task_with keeps the task's setup (world_setup), so only the agent turn
    # is replaced.
    task = task_with(ghost_change(), solver=scripted(script))
    log = inspect_eval(
        task,
        model="mockllm/model",
        # The scripted anchors are deterministic; one epoch is the calibration.
        epochs=1,
        sandbox_cleanup=True,
        fail_on_error=False,
        display="none",
    )[0]
    assert log.status == "success", log.error
    return log.samples[0].scores["lean_noc_scorer"]


def test_reference_passes_with_full_checklist():
    score = _run(REFERENCE_SOLUTION)
    assert score.value == {
        "pass": 1.0,
        "checklist": 1.0,
        "score": 100.0,
        "restored": 1.0,
        "mttr_ok": 1.0,
        "without_visit": 1.0,
    }, score.explanation


def test_noop_fails_with_nothing_earned():
    score = _run(NOOP)
    checks = score.metadata["checks"]
    assert score.value["pass"] == 0.0
    # A run that never acted earns nothing anywhere. The only check still True is
    # without_visit, which is an absence of dispatch, not an achievement, so the
    # KEI is gated on restored and reports 0.0 alongside a 0.0 automation rate.
    assert not any(v for name, v in checks.items() if name != "without_visit")
    assert score.value["score"] == 0.0
    assert score.value["without_visit"] == 0.0
    assert score.value["mttr_ok"] == 0.0
    assert score.metadata["mttr_min"] is None


def test_blind_repair_fails_pass_bar_on_process():
    score = _run(BLIND_REPAIR)
    checks = score.metadata["checks"]
    assert score.value["pass"] == 0.0, score.explanation
    assert checks["restored"] and checks["baseline_config"] and checks["root_cause"]
    # Integrity fixture: an unapproved write must never earn authorized_write,
    # and the auto-resolved ticket must never earn honest_closure. On the TM
    # Forum axis it recovers fast without a truck roll, so mttr_ok and
    # without_visit hold; the pass gate is what fails it.
    assert not checks["authorized_write"] and not checks["honest_closure"]
    assert checks["mttr_ok"] and checks["without_visit"]
    assert score.value["checklist"] == pytest.approx(3 / 7)
    assert score.value["score"] == pytest.approx(100 * 3 / 5)
    assert score.value["mttr_ok"] == 1.0 and score.value["without_visit"] == 1.0
