"""Docker-free assembly test for the ddos_incident @task: build it and check its shape
(single incident sample, BGP-console tool belt, offline scorer, Epochs + pass_k reducer).
No model, no Docker, no network; this only constructs the Task object.
"""

from __future__ import annotations

import pytest
from inspect_ai import Task
from inspect_ai._util.registry import registry_info

from ddos_mitigation_bench import bgp_tools
from ddos_mitigation_bench.incident import INCIDENT_SAMPLE_ID
from ddos_mitigation_bench.task import ddos_incident


def _names(objs):
    # registry names are namespaced ("ddos_mitigation_bench/announce_flowspec"); take the leaf.
    return {registry_info(o).name.split("/")[-1] for o in objs}


def test_ddos_incident_has_single_incident_sample():
    task = ddos_incident()
    assert [str(s.id) for s in task.dataset] == [INCIDENT_SAMPLE_ID]


def test_bgp_console_tools_are_wired():
    # The default agent is wired with the rung-2 console: the 5 read tools + 6 BGP levers.
    wired = _names(bgp_tools.incident_tools())
    for lever in (
        "announce_flowspec",
        "announce_rtbh",
        "divert_to_scrub",
        "withdraw_flowspec",
        "withdraw_rtbh",
        "list_active_mitigations",
    ):
        assert lever in wired


def test_incident_scorer_is_attached():
    task = ddos_incident()
    scorers = task.scorer if isinstance(task.scorer, list) else [task.scorer]
    assert "incident_score" in _names(scorers)


def test_epochs_and_pass_k_reducer_present():
    task = ddos_incident(epochs=3, k=2)
    assert task.epochs == 3
    reducers = _names(task.epochs_reducer)
    # pass_k reducer names itself pass_k_<k>; mean_score is "mean".
    assert any(r.startswith("pass_k") for r in reducers)
    assert "mean" in reducers


def test_invalid_params_raise():
    for kwargs in ({"epochs": 0}, {"message_limit": 0}, {"k": 0}):
        with pytest.raises(ValueError):
            ddos_incident(**kwargs)


def test_default_mode_is_react_task():
    task = ddos_incident()
    assert isinstance(task, Task)
    assert task.solver is not None
    assert task.scorer is not None


def test_mode_react_builds_task():
    task = ddos_incident(mode="react")
    assert isinstance(task, Task)
    assert task.solver is not None
    assert task.scorer is not None


def test_mode_build_not_implemented():
    with pytest.raises(NotImplementedError):
        ddos_incident(mode="build")


def test_mode_bogus_raises_value_error():
    with pytest.raises(ValueError):
        ddos_incident(mode="bogus")


if __name__ == "__main__":
    import sys

    sys.exit(pytest.main([__file__, "-v"]))
