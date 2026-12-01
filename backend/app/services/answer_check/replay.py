"""Replay: the answers already given, checked again by level 1 as the code checks them now.

Before an upgrade, or after a change to the check, it shows what would change on real answers:
flags that would disappear (fixed false alarms, or errors no longer caught) and flags that would
appear (new checks, or new false alarms). Level 1 only: no model is called, nothing is written.

    docker compose exec api python -m app.cli check-replay --days 30

Each answer is checked against the passages it cites, as stored with it (Sources). An answer given in
blocks is read from its blocks (kept with its check); an older answer from its Markdown.
"""

import uuid
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ChatMessage, Tenant
from app.models.base import utcnow
from app.services import answer_check, answer_format
from app.services.answer import checked_text


@dataclass
class Change:
    chat_id: uuid.UUID
    message_id: uuid.UUID
    gone: list[str] = field(default_factory=list)   # flagged before, not now
    new: list[str] = field(default_factory=list)    # flagged now, not before
    soft: list[str] = field(default_factory=list)   # new, but shown only if level 2 also rejects the statement


@dataclass
class Report:
    answers: int = 0
    unchanged: int = 0
    changes: list[Change] = field(default_factory=list)


def _key(issue: dict) -> str:
    return f'{issue.get("kind")}: {issue.get("text") or ""}'.strip()


def replay(db: Session, days: int = 30, limit: int = 1000) -> Report:
    since = utcnow() - timedelta(days=days)
    names = [n for n in db.scalars(select(Tenant.name)) if n]
    rows = db.scalars(select(ChatMessage).where(ChatMessage.role == "assistant", ChatMessage.status == "ok",
                                                ChatMessage.created_at >= since)
                      .order_by(ChatMessage.created_at.desc()).limit(limit)).all()
    report = Report()
    for m in rows:
        check = m.check or {}
        if check.get("redacted") or check.get("hidden") or not m.citations:
            continue
        citations = [c for c in m.citations if isinstance(c, dict) and c.get("n") is not None]
        passages = {int(c["n"]): checked_text(c.get("text") or "", c.get("document"), c.get("heading"), c.get("version")) for c in citations}
        general = {int(c["n"]) for c in citations if c.get("is_general")}
        units = answer_check.units.from_blocks(answer_format.load(check["blocks"])) if check.get("blocks") else None
        now = answer_check.level1(m.content, citations, passages, general=general, names=names, units=units)
        before = {_key(i) for i in check.get("issues") or [] if 1 in (i.get("level") or [])}
        hard = {_key(i) for i in now if not i.get("soft")}
        soft = {_key(i) for i in now if i.get("soft")}
        report.answers += 1
        change = Change(m.chat_id, m.id, sorted(before - hard - soft), sorted(hard - before), sorted(soft - before))
        if change.gone or change.new or change.soft:
            report.changes.append(change)
        else:
            report.unchanged += 1
    return report
