"""Answers written in the background, and the step each one is at.

A question can take minutes on a small server (search, reranking, the model, the answer check, a
rewrite). A request that long is cut by proxies (Cloudflare: about 100 s; a company proxy often
60 s), and the answer is lost for the browser though the server finishes it. So the browser asks
with `Prefer: respond-async` (RFC 7240): the question and an empty answer with status "pending" are
saved at once (HTTP 202), the answer is written in the background, and the browser asks for it
every second or two. Each step records itself on the answer as it starts (`progress`), so what the
User sees is what Mentis is doing, never a guess or a timer.
"""

import logging
import uuid
from datetime import timedelta

from sqlalchemy import update

from app.core import db as db_module
from app.models.base import utcnow
from app.models import ChatMessage

_log = logging.getLogger("mentis.answer")

# The steps, in order. Shown to the User (frontend: chat/MessageView PROGRESS).
STAGES = ("queued", "integrations", "search", "rerank", "more", "write", "gaps", "check", "rewrite")
STALE = timedelta(minutes=15)  # an answer still pending after this was interrupted (a restart)
INTERRUPTED = "The answer was interrupted (Mentis was restarted). Ask the question again."


def reporter(message_id: uuid.UUID):
    """A function that records a step on the answer being written, in its own short transaction
    (the answer's own session holds its work until the end)."""
    def report(stage: str) -> None:
        if stage not in STAGES:
            return
        db_module.get_engine()
        session = db_module._SessionLocal()  # noqa: SLF001 - one short transaction per step
        try:
            session.execute(update(ChatMessage).where(ChatMessage.id == message_id, ChatMessage.status == "pending")
                            .values(progress=stage))
            session.commit()
        except Exception:  # noqa: BLE001 - progress is information: it never stops the answer
            session.rollback()
            _log.warning("could not record the step %s of answer %s", stage, message_id, exc_info=True)
        finally:
            session.close()
    return report


def expire(db, m: ChatMessage) -> bool:
    """An answer pending for longer than STALE was interrupted: marked as an error, so the chat can
    go on. True when it changed."""
    created = m.created_at if m.created_at.tzinfo else m.created_at.replace(tzinfo=utcnow().tzinfo)
    if m.status != "pending" or utcnow() - created < STALE:
        return False
    m.status, m.progress, m.content = "error", None, INTERRUPTED
    return True
