"""``record_required: Y`` cards complete only with a document number or ``.md`` path."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hermes_cli import kanban_db as kb
from hermes_cli import kanban_db_connect as kbc
from hermes_cli.kanban_record_gate import RecordGateBlockedError


@pytest.fixture
def conn(tmp_path, monkeypatch):
    home = tmp_path / ".hermes"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("HERMES_RECORD_GATE", "1")
    kb._INITIALIZED_PATHS.discard(str(kb.kanban_db_path(board="default").resolve()))
    kb.init_db()
    with kbc.connect() as c:
        yield c


def _claimed(conn, body="record_required: Y") -> str:
    tid = kb.create_task(conn, title="demo", body=body, assignee="coder")
    assert kb.claim_task(conn, tid, claimer=kb._claimer_id()) is not None
    return tid


def _status(conn, tid):
    return conn.execute("SELECT status FROM tasks WHERE id = ?", (tid,)).fetchone()["status"]


def test_blocks_without_evidence_and_leaves_the_card_running(conn):
    tid = _claimed(conn)
    with pytest.raises(RecordGateBlockedError):
        kb.complete_task(conn, tid, result="done", summary="see 2026-DEV-173")  # summary is not evidence
    assert _status(conn, tid) == "running"
    kinds = [e.kind for e in kb.list_events(conn, tid)]
    assert "completion_blocked_record_required" in kinds and "completed" not in kinds


@pytest.mark.parametrize("kwargs", [
    {"result": "등재 2026-DEV-173"},
    {"result": "등재 2027-HR-01"},
    {"result": "docs/dev/report.md"},
    {"result": "done", "metadata": {"record": "2026-DEV-173"}},
])
def test_evidence_completes(conn, kwargs):
    tid = _claimed(conn)
    assert kb.complete_task(conn, tid, **kwargs)
    assert _status(conn, tid) == "done"


def test_marker_in_a_comment_counts(conn):
    tid = _claimed(conn, body="plain")
    kb.add_comment(conn, tid, "reviewer", "record_required=Y")
    with pytest.raises(RecordGateBlockedError):
        kb.complete_task(conn, tid, result="done")


def test_unmarked_card_and_disabled_gate_complete(conn, monkeypatch):
    assert kb.complete_task(conn, _claimed(conn, body="plain"), result="done")
    monkeypatch.delenv("HERMES_RECORD_GATE")
    assert kb.complete_task(conn, _claimed(conn), result="done")


def test_config_key_enables_the_gate(conn, monkeypatch):
    from hermes_constants import get_hermes_home
    monkeypatch.delenv("HERMES_RECORD_GATE")
    (get_hermes_home() / "config.yaml").write_text("kanban:\n  record_gate: true\n", encoding="utf-8")
    with pytest.raises(RecordGateBlockedError):
        kb.complete_task(conn, _claimed(conn), result="done")


def test_worker_tool_reports_the_reason(conn, monkeypatch):
    from tools import kanban_tools
    tid = _claimed(conn)
    monkeypatch.setenv("HERMES_KANBAN_TASK", tid)
    monkeypatch.setenv("HERMES_KANBAN_RUN_ID", str(kb.get_task(conn, tid).current_run_id))
    reply = json.loads(kanban_tools._handle_complete({"task_id": tid, "result": "done"}))
    assert "record_required" in reply["error"]
    assert _status(conn, tid) == "running"
