"""Record gate: a card marked ``record_required: Y`` completes only with written evidence.

Off unless ``kanban.record_gate`` is true or ``HERMES_RECORD_GATE`` is set. The marker may sit in the
card body, its comments, or any run's handoff; the evidence (a document number such as
``2026-DEV-173``, or a ``.md`` path) must be in the result or metadata.
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any, Optional

from utils import env_var_enabled

_REQUIRED_RE = re.compile(r"\brecord_required\s*[:=]\s*Y\b", re.IGNORECASE)
_DOC_ID_RE = re.compile(r"\b20\d{2}-[A-Z]{2,4}-\d{2,4}\b")
_MD_PATH_RE = re.compile(r"(?<![\w./-])[^\s`'\"<>|]+\.md(?=$|[\s`'\"<>|,;:)\]}])")


class RecordGateBlockedError(ValueError):
    """``complete_task`` refused: the card needs a record and none was given."""

    def __init__(self, task_id: str):
        self.task_id = task_id
        super().__init__(
            "record_required 카드입니다. result에 문서번호(예: 2026-DEV-173) "
            "또는 등재된 .md 경로를 기록한 뒤 다시 완료하세요."
        )


def record_gate_enabled() -> bool:
    if env_var_enabled("HERMES_RECORD_GATE"):
        return True
    from hermes_cli.config import cfg_get, load_config
    return cfg_get(load_config(), "kanban", "record_gate", default=False) is True


def _text(value: Any) -> str:
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    return "" if value is None else str(value)


def _has_evidence(*values: Any) -> bool:
    text = "\n".join(_text(value) for value in values)
    return bool(_DOC_ID_RE.search(text) or _MD_PATH_RE.search(text))


def enforce_record_gate(
    conn: sqlite3.Connection, task_id: str, *, result: Optional[str], summary: Optional[str],
    metadata: Optional[dict],
) -> None:
    """Raise :class:`RecordGateBlockedError`, after an auditable event, when the card needs a record
    it does not have. The card itself is not changed."""
    if not record_gate_enabled():
        return
    row = conn.execute("SELECT body, result FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None:
        return
    marked = [row["body"], row["result"], result, summary, metadata]
    marked += [r[0] for r in conn.execute(
        "SELECT metadata FROM task_runs WHERE task_id = ? UNION ALL "
        "SELECT body FROM task_comments WHERE task_id = ?", (task_id, task_id))]
    if not any(_REQUIRED_RE.search(_text(value)) for value in marked):
        return
    if _has_evidence(row["result"], result, metadata):
        return
    from hermes_cli.kanban_db import _append_event, write_txn
    error = RecordGateBlockedError(task_id)
    with write_txn(conn):
        _append_event(conn, task_id, "completion_blocked_record_required",
                      {"reason": "missing_record_evidence", "message": str(error)})
    raise error
