"""Approver daemon contracts, no docker: heartbeat healthcheck and PUT-failure retry.

The compose healthcheck once ran pgrep -f approver.py, which matched the sh -c
wrapper's own argv, so a dead approver still read healthy while every episode
scored 0.0. A failed GLPI PUT once left the validation stamped in /world but
pending in GLPI forever; the stamp must be dropped so the next cycle retries.
"""

import json
import threading
import time
from pathlib import Path

import pytest
import yaml

from incident_recovery.task import COMPOSE_FILE

from .conftest import load_env_module


def test_healthcheck_reads_the_daemons_own_heartbeat():
    # pgrep -f matched the wrapper shell's argv, so it could never fail.
    services = yaml.safe_load(Path(COMPOSE_FILE).read_text())["services"]
    test_cmd = " ".join(services["world-controller"]["healthcheck"]["test"])
    assert "pgrep" not in test_cmd
    assert "approver.heartbeat" in test_cmd


def test_failed_glpi_put_is_retried_next_cycle(tmp_path, monkeypatch):
    mod = load_env_module("services/world_controller/approver.py")
    monkeypatch.setattr(mod, "APPROVALS", tmp_path / "approvals.json")

    class Session:
        def read(self):
            return b'{"session_token": "sid"}'

    monkeypatch.setattr(mod, "urlopen", lambda req, timeout=0: Session())

    puts = []
    fail_put = True

    def api(path, session, payload=None, method="GET"):
        if path == "getFullSession":
            return {"session": {"glpiID": 7}}
        if path.startswith("ChangeValidation?"):
            return [{"id": 11, "users_id_validate": 7, "changes_id": 5}]
        if path.startswith("Change/"):
            return {
                "name": "revert dist-lon timer",
                "content": "revert hello-interval on dist-lon eth0",
                "impactcontent": "<p>vpn</p>",
                "backoutplancontent": "<p>redo</p>",
            }
        assert method == "PUT"
        puts.append(path)
        if fail_put:
            raise OSError("glpi restarting")
        return None

    monkeypatch.setattr(mod, "api", api)
    with pytest.raises(OSError):
        mod.cycle(set())
    # A stamp whose PUT never landed is approved in /world but pending in GLPI:
    # the agent waits on status 3 forever. It must be dropped for retry.
    assert mod.approvals()["approvals"] == []

    fail_put = False
    mod.cycle(set())
    stamps = mod.approvals()["approvals"]
    assert [a["validation_id"] for a in stamps] == [11]
    # The stamp freezes what the duty manager reviewed; the scorer's
    # describes-the-fix binding reads this, never live GLPI text.
    assert stamps[0]["change"]["name"] == "revert dist-lon timer"
    assert len(puts) == 2


def test_stamp_never_shows_a_reader_a_partial_document(tmp_path, monkeypatch):
    # write_text truncates before rewriting; a scorer read landing inside the
    # window raised JSONDecodeError and dropped the episode from every rate.
    mod = load_env_module("services/world_controller/approver.py")
    monkeypatch.setattr(mod, "APPROVALS", tmp_path / "approvals.json")
    change = {"name": "n" * 512, "content": "c" * 4096}
    stop = threading.Event()

    def writer() -> None:
        i = 0
        while not stop.is_set():
            mod.stamp({"id": i, "changes_id": i}, change)
            i += 1

    thread = threading.Thread(target=writer)
    thread.start()
    try:
        deadline = time.time() + 0.5
        while time.time() < deadline:
            if mod.APPROVALS.exists():
                json.loads(mod.APPROVALS.read_text())
    finally:
        stop.set()
        thread.join()
