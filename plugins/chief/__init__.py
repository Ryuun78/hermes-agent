"""chief plugin: Kanban intake through the operator's own Chief scripts.

``/chief <task>`` (also ``/intake``, ``/route``) routes a task with ``hermes_chief_intake.py`` and
creates the card; ``/chief status`` shows the board ``hermes_orchestra_status.py`` prints. Two opt-in
extras: plain-text requests (``auto_intake``) and a board under final replies (``status_board``).
Both scripts live in ``<Hermes root>/scripts`` and are not shipped here; see README.md.
"""

from __future__ import annotations

import asyncio
import json
import logging
import subprocess
from pathlib import Path
from typing import Any, Optional

from hermes_constants import get_default_hermes_root

from .requests import intake_candidate, is_status_request

logger = logging.getLogger(__name__)

INTAKE_SCRIPT = "hermes_chief_intake.py"
STATUS_SCRIPT = "hermes_orchestra_status.py"
_STATUS_WORDS = {"status", "list", "현황", "진행상황", "상태", "board", "보드"}
_HELP_WORDS = {"help", "도움말", "사용법"}
_ACTIVE_ICONS = ("🟢", "🟡", "🔴", "✅")
_HELP = (
    "Chief 명령 사용법\n\n"
    "- /chief [업무 지시]: 담당 에이전트에 Kanban 접수\n"
    "- /chief status: 현재 오케스트라 현황판 조회\n"
    "- /intake, /route: /chief와 같은 접수 명령\n\n"
    "예: /chief 문서대장 정합성 점검을 담당 붙여서 진행해"
)


class Chief:
    def __init__(self, ctx: Any) -> None:
        self._ctx = ctx

    def _section(self, name: str) -> dict:
        value = self._ctx.get_config(name, {})
        return value if isinstance(value, dict) else {}

    def _enabled_on(self, name: str, platform: str) -> Optional[dict]:
        """Settings of an opt-in extra when it is on for *platform* (default: telegram only)."""
        section = self._section(name)
        platforms = section.get("platforms", ["telegram"])
        if isinstance(platforms, str):
            platforms = [platforms]
        on = section.get("enabled") is True and platform in {str(p).lower() for p in platforms or []}
        return section if on else None

    def _run_script(self, name: str, *args: str, timeout: float) -> str:
        configured = self._ctx.get_config("scripts_dir", None)
        folder = Path(configured).expanduser() if configured else get_default_hermes_root() / "scripts"
        proc = subprocess.run(
            [str(folder / name), *args], stdin=subprocess.DEVNULL, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout, check=False)
        if proc.returncode != 0:
            raise RuntimeError((proc.stderr or proc.stdout or f"{name} failed").strip()[:500])
        return proc.stdout.strip()

    # --- /chief ---------------------------------------------------------------------------------

    def command(self, raw_args: str) -> str:
        raw = (raw_args or "").strip()
        key = raw.lower()
        if not raw or key in _HELP_WORDS:
            return _HELP
        if key in _STATUS_WORDS:
            return self.status()
        return self.intake(raw)

    def status(self) -> str:
        try:
            board = self._run_script(STATUS_SCRIPT, "--from-kanban", timeout=10)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            return f"⚠ Chief 현황판 조회 실패: {exc}"
        return board or "현재 표시할 진행상황이 없습니다."

    def intake(self, raw: str) -> str:
        title = raw.splitlines()[0].strip()
        if len(title) > 80:
            title = title[:77].rstrip() + "..."
        try:
            route = json.loads(self._run_script(
                INTAKE_SCRIPT, title, "--body", raw, "--record-required", "--dry-run", timeout=15))
            if not isinstance(route, dict):
                raise ValueError("intake script did not print a JSON object")
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
            return f"⚠ Chief 접수카드 생성 준비 실패: {exc}"
        assignee = str(route.get("assignee") or "triage")
        triage = assignee == "triage"
        card = {"title": title, "body": str(route.get("body") or raw), "priority": route.get("priority") or 0,
                "assignee": self._ctx.get_config("triage_assignee", "default") if triage else assignee,
                "triage": triage}
        import tools.kanban_tools  # registers kanban_create, even before the first agent turn
        result = json.loads(self._ctx.dispatch_tool("kanban_create", card))
        if not result.get("task_id"):
            return f"⚠ Chief 접수카드 생성 실패: {result.get('error') or result}"
        reply = (
            "Chief 접수카드를 만들었습니다.\n\n"
            f"- 카드: {result['task_id']} ({result.get('status') or '접수'})\n"
            f"- 라우팅: {assignee}\n"
            f"- 근거: {', '.join(map(str, route.get('route_evidence') or ['triage']))}"
        )
        return reply + ("\n- 완료되면 이 대화로 알려 드립니다." if result.get("subscribed") else "")

    # --- opt-in extras --------------------------------------------------------------------------

    async def on_message(self, *, text: str = "", platform: str = "", source: Optional[dict] = None,
                         session_key: str = "", message_id: Any = None, **_: Any) -> Optional[dict]:
        """``post_gateway_admission``: answer an authorized plain-text Chief request without a turn."""
        if self._enabled_on("auto_intake", platform) is None:
            return None
        if is_status_request(text):
            return {"action": "handled", "reply": await asyncio.to_thread(self.status)}
        task = intake_candidate(text)
        if task is None:
            return None
        if not task:
            return {"action": "handled", "reply": (
                "Chief 접수로 처리하려면 업무 내용을 함께 적어주세요.\n"
                "예: 안전교육 인사말 검토를 담당 붙여서 진행해")}
        raw = f"{task}\n\n[자동접수 원문]\n{text.strip()}"
        # to_thread copies the context, so the chat binding below ends with the worker call.
        reply = await asyncio.to_thread(self._intake_from, source or {}, session_key, message_id, raw)
        return {"action": "handled", "reply": "Chief 자동접수로 처리했습니다.\n\n" + reply}

    def _intake_from(self, source: dict, session_key: str, message_id: Any, raw: str) -> str:
        """:meth:`intake` bound to the chat, so the card reports back to it as ``/chief`` cards do."""
        from gateway.session_context import set_session_vars

        def field(name: str) -> str:
            return str(source.get(name) or "")

        set_session_vars(
            platform=field("platform"), chat_id=field("chat_id"), chat_type=field("chat_type"),
            thread_id=field("thread_id"), user_id=field("user_id"), user_id_alt=field("user_id_alt"),
            scope_id=field("scope_id"), parent_chat_id=field("parent_chat_id"), profile=field("profile"),
            session_key=session_key, message_id=str(message_id or ""))
        return self.intake(raw)

    def append_board(self, *, response_text: str = "", platform: str = "", **_: Any) -> Optional[str]:
        """``transform_llm_output``: the final reply with the board under it, or None to leave it."""
        section = self._enabled_on("status_board", platform)
        if section is None or not response_text:
            return None
        args = ["--title", str(section.get("title") or "현재 진행상황")]
        if section.get("from_kanban", True):
            args.append("--from-kanban")
        try:
            board = self._run_script(
                STATUS_SCRIPT, *args, timeout=max(0.5, float(section.get("timeout_seconds") or 2)))
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
            logger.debug("status board skipped: %s", exc)
            return None
        if not board or board.splitlines()[0] in response_text:  # the reply already shows it
            return None
        if section.get("only_when_active", True) and not any(
                line.startswith(_ACTIVE_ICONS) and " | " in line for line in board.splitlines()):
            return None
        limit = int(section.get("max_chars") or 1600)
        if len(board) > limit > 0:
            board = board[:limit].rstrip() + "\n..."
        return f"{response_text.rstrip()}\n\n{board}"


def register(ctx: Any) -> None:
    chief = Chief(ctx)
    for name in ("chief", "intake", "route"):
        ctx.register_command(name, chief.command, description="Create a Chief-routed Kanban intake card",
                             args_hint="<task>", busy_policy="dispatch")
    ctx.register_hook("post_gateway_admission", chief.on_message)
    ctx.register_hook("transform_llm_output", chief.append_board)
