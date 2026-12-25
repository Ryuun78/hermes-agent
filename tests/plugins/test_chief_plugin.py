"""Bundled ``chief`` plugin: intake, status and the opt-in chat extras, through the real loader."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

from hermes_cli import kanban_db as kb
from hermes_cli import kanban_db_connect as kbc

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the scripts are run by shebang")

SOURCE = {"platform": "telegram", "chat_id": "42", "chat_type": "dm", "user_id": "7"}
BOARD = "🟢 dev | 문서 점검"


def _script(folder: Path, name: str, body: str) -> None:
    path = folder / name
    path.write_text(f"#!{sys.executable}\nimport json, sys\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / ".hermes"
    (home / "scripts").mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    _script(home / "scripts", "hermes_chief_intake.py",
            "a = sys.argv\n"
            "print(json.dumps({'assignee': 'triage' if '모름' in a[1] else 'dev', 'priority': 3,\n"
            "  'body': a[a.index('--body') + 1] + '\\nrecord_required: Y', 'route_evidence': ['문서']}))")
    _script(home / "scripts", "hermes_orchestra_status.py", f"print({BOARD!r})")
    kb._INITIALIZED_PATHS.discard(str(kb.kanban_db_path(board="default").resolve()))
    kb.init_db()
    return home


def _load(home: Path, **settings):
    (home / "config.yaml").write_text(json.dumps({"plugins": {
        "enabled": ["chief"], "entries": {"chief": {"settings": settings}}}}), encoding="utf-8")
    from hermes_cli.plugins import PluginManager
    manager = PluginManager()
    manager.discover_and_load()
    assert manager._plugins["chief"].enabled, manager._plugins["chief"].error
    return manager


def _command(manager, text):
    return manager._plugin_commands["chief"]["handler"](text)


def _hook(manager, text, platform="telegram"):
    results = asyncio.run(manager.ainvoke_hook(
        "post_gateway_admission", session_key="s", platform=platform, source=SOURCE,
        message_id="9", text=text))
    return results[0] if results else None


def _tasks():
    with kbc.connect() as conn:
        return kb.list_tasks(conn)


def test_command_creates_the_routed_card(home):
    manager = _load(home)
    reply = _command(manager, "문서대장 정합성 점검")
    [task] = _tasks()
    assert (task.title, task.assignee, task.priority) == ("문서대장 정합성 점검", "dev", 3)
    assert "record_required: Y" in task.body
    assert task.id in reply


def test_unrouted_task_is_parked_in_triage(home):
    _command(_load(home), "담당 모름 업무")
    assert [t.status for t in _tasks()] == ["triage"]


def test_status_and_missing_script(home):
    manager = _load(home)
    assert _command(manager, "현황") == BOARD
    (home / "scripts" / "hermes_orchestra_status.py").unlink()
    assert "실패" in _command(manager, "status")
    (home / "scripts" / "hermes_chief_intake.py").unlink()
    assert "실패" in _command(manager, "새 업무 하나")
    assert _tasks() == []


def test_plain_text_is_ignored_until_enabled(home):
    assert _hook(_load(home), "안전교육 인사말 검토를 담당 붙여서 진행해") is None
    assert _tasks() == []


def test_plain_text_intake_subscribes_the_chat(home):
    manager = _load(home, auto_intake={"enabled": True})
    outcome = _hook(manager, "안전교육 인사말 검토를 담당 붙여서 진행해")
    assert outcome["action"] == "handled"
    [task] = _tasks()
    assert task.title == "안전교육 인사말 검토"
    from hermes_cli import kanban_db_notify
    with kbc.connect() as conn:
        [sub] = kanban_db_notify.list_notify_subs(conn, task.id)
    assert (sub["platform"], sub["chat_id"]) == ("telegram", "42")


def test_plain_text_edge_cases(home):
    manager = _load(home, auto_intake={"enabled": True})
    assert _hook(manager, "오늘 날씨 어때?") is None
    assert _hook(manager, "안전교육 인사말 검토를 담당 붙여서 진행해", platform="slack") is None
    assert "업무 내용" in _hook(manager, "이거 카드로 등록해줘")["reply"]
    assert _hook(manager, "업무 현황 보여줘")["reply"] == BOARD
    assert _tasks() == []


def test_board_is_appended_only_when_enabled_and_active(home):
    def final(manager, platform="telegram"):
        return manager.invoke_hook("transform_llm_output", response_text="답변", session_id="s",
                                   model="m", platform=platform)
    assert not any(final(_load(home)))
    on = _load(home, status_board={"enabled": True})
    assert final(on) == [f"답변\n\n{BOARD}"]
    assert not any(final(on, platform="slack"))
    assert not any(on.invoke_hook("transform_llm_output", response_text=BOARD, session_id="s", model="m",
                                  platform="telegram"))
    _script(home / "scripts", "hermes_orchestra_status.py", "print('⚪ 대기 없음')")
    assert not any(final(on))
