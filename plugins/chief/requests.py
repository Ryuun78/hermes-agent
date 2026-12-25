"""Recognise Korean plain-text requests addressed to the Chief."""

from __future__ import annotations

import re
from typing import Optional

_INTAKE_RE = re.compile(
    r"("
    r"(?:카드|칸반|kanban).{0,16}(?:등록|생성|만들|올려|접수)"
    r"|(?:등록|접수).{0,16}(?:카드|칸반|kanban)"
    r"|(?:담당|에이전트|팀장).{0,24}(?:붙여|배정|나눠|라우팅|맡겨)"
    r"|(?:비서실장|chief).{0,16}(?:접수|등록|라우팅)"
    r")",
    re.IGNORECASE | re.DOTALL,
)

_STRIP_RE = re.compile(
    r"("
    r"(?:이\s*)?(?:업무|일|작업|건)?\s*(?:을|를)?\s*(?:카드|칸반|kanban)(?:으로|로)?\s*"
    r"(?:등록|생성|만들어|만들|올려|접수)(?:해줘|해주세요|해|해라)?"
    r"|(?:카드|칸반|kanban)(?:으로|로|에)?\s*(?:올려줘|올려|등록해줘|등록해|만들어줘|만들어)"
    r"|(?:담당|에이전트|팀장)(?:을|를)?\s*(?:붙여서|붙여|배정해서|배정|나눠서|나눠|라우팅해서|라우팅|맡겨서|맡겨)"
    r"|(?:비서실장|chief)(?:이|가)?\s*(?:접수|등록|라우팅)(?:해줘|해주세요|해)?"
    r")",
    re.IGNORECASE | re.DOTALL,
)

_UNDERSPECIFIED_RE = re.compile(
    r"^(?:이거|이것|이\s*일|이\s*작업|이\s*건|방금\s*(?:것|내용)|위\s*(?:내용|건))\s*$",
    re.IGNORECASE,
)

_STATUS_RE = re.compile(
    r"("
    r"^(?:chief\s*)?(?:진행\s*판|진행\s*현황|현재\s*진행\s*상황|오케스트라\s*현황|업무\s*현황|작업\s*현황)"
    r"(?:을|를|이|가)?\s*(?:보여줘|보여주세요|알려줘|알려주세요|조회해줘|조회|확인해줘|확인|브리핑해줘|브리핑)?$"
    r"|^(?:지금|현재)\s*(?:뭐|무엇|어떤\s*일|무슨\s*일).{0,16}(?:진행\s*중|진행되고|하고\s*있|돌아가)"
    r")",
    re.IGNORECASE | re.DOTALL,
)


def intake_candidate(text: str) -> Optional[str]:
    """The task in an intake request: None = not a request, "" = a request that names no task."""
    raw = (text or "").strip()
    if not raw or raw.startswith("/") or not _INTAKE_RE.search(raw):
        return None
    task = re.sub(r"\s+", " ", _STRIP_RE.sub("", raw)).strip(" \t\r\n:：-–—,.，。")
    task = re.sub(
        r"\s*(?:진행해줘|진행해주세요|진행해|진행|처리해줘|처리해주세요|처리해|처리)$", "", task).strip()
    task = re.sub(r"\s*(?:을|를)$", "", task).strip()
    return "" if len(task) < 6 or _UNDERSPECIFIED_RE.match(task) else task


def is_status_request(text: str) -> bool:
    """Whether the whole message asks for the status board."""
    raw = (text or "").strip()
    if not raw or raw.startswith("/"):
        return False
    return bool(_STATUS_RE.search(re.sub(r"\s+", " ", raw).strip(" \t\r\n?？!！.。")))
