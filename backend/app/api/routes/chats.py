"""Chats: each user sees only their own. The customer scope is chosen with the first message and never changes.

Who can chat: Users and Tenant Admins, on the customers assigned to them (or "All customers");
Super Admins have no chat.
Log events carry metadata only, never questions or answers.
"""

import logging
import time
import uuid
from datetime import datetime

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    status,
)
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, require_roles
from app.api.schemas import name_type
from app.core.db import get_db
from app.core.ratelimit import user_rate_limit
from app.core import via_key
from app.models import ApiKey, Chat, ChatMessage, ChatShare, Role, Tenant, User
from app.models.base import utcnow
from app.services import (
    access,
    answer_check,
    answer_format,
    answer_progress,
    chat_redaction,
    chat_visibility,
    integrations,
)
from app.services import answer as answering
from app.services.answer_check import runner as check_runner
from app.services.embeddings import EmbeddingError
from app.services.llm import LLMError, LLMRefusal
from app.services.logs import log_event
from app.services.public_errors import public_message
from app.services.vector_index import VectorIndexError

_log = logging.getLogger("mentis.chats")
router = APIRouter(prefix="/chats", tags=["chats"])
# Super Admins manage the platform: no chat, no customer content.
readers = require_roles(Role.TENANT_ADMIN, Role.USER)

MAX_QUESTION = 4000


def _respond_async(request: Request, response: Response) -> bool:
    """`Prefer: respond-async` (RFC 7240): the answer is written in the background (HTTP 202)."""
    prefs = {p.strip().split("=")[0].lower() for p in request.headers.get("prefer", "").split(",")}
    if "respond-async" not in prefs:
        return False
    response.status_code = status.HTTP_202_ACCEPTED
    response.headers["Preference-Applied"] = "respond-async"
    return True


# --- Schemas -------------------------------------------------------------------

class MessageOut(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    status: str
    citations: list
    followups: list
    tenants: list
    provider_name: str | None
    model: str | None
    latency_ms: int | None  # since 0.7.12 the time the User waited (search included); before, the model's time
    feedback: int | None
    created_at: datetime
    check: dict | None = None  # answer check result (see services/answer_check)
    guide: bool = False        # the reply to a greeting: what can be asked, not a "not found"
    progress: str | None = None  # the step of an answer being written (status "pending"): services/answer_progress


class ChatSummary(BaseModel):
    id: uuid.UUID
    title: str
    scope_tenant_id: uuid.UUID | None
    scope_name: str
    updated_at: datetime
    use_general: bool = True  # General Knowledge Base searched with the customer
    integration_ids: list[uuid.UUID] = []  # integrations chosen with #


class ChatOut(ChatSummary):
    scope_available: bool
    shared: bool = False  # an active share link exists
    messages: list[MessageOut]


class NewChat(BaseModel):
    tenant_id: uuid.UUID | None = None  # None = All customers
    use_general: bool = True            # turned off only explicitly by the user
    integration_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)  # # integrations of the customer
    message: str = Field(min_length=1, max_length=MAX_QUESTION)


class NewMessage(BaseModel):
    message: str = Field(min_length=1, max_length=MAX_QUESTION)


class Rename(BaseModel):
    title: name_type(1, 120) | None = None
    use_general: bool | None = None
    integration_ids: list[uuid.UUID] | None = Field(default=None, max_length=20)


class Feedback(BaseModel):
    value: int | None  # 1, -1 or null to clear


class Exchange(BaseModel):
    chat: ChatSummary
    question: MessageOut
    answer: MessageOut


class IntegrationOption(BaseModel):
    id: uuid.UUID
    name: str
    product: str
    type: str  # ticketing | edr | siem


class ScopeOption(BaseModel):
    id: uuid.UUID | None
    name: str
    is_general: bool


# --- Helpers -------------------------------------------------------------------

def _scope_name(db: Session, chat: Chat) -> str:
    if chat.scope_tenant_id is None:
        return answering.all_label(db.get(User, chat.user_id))
    t = db.get(Tenant, chat.scope_tenant_id)
    return t.name if t else "Deleted customer"


def _summary(db: Session, chat: Chat) -> ChatSummary:
    return ChatSummary(id=chat.id, title=chat.title, scope_tenant_id=chat.scope_tenant_id,
                       scope_name=_scope_name(db, chat), updated_at=chat.updated_at, use_general=chat.use_general,
                       integration_ids=_chat_integrations(db, chat))


def _chat_integrations(db: Session, chat: Chat) -> list[uuid.UUID]:
    """The chat's # integrations that are still usable (a removed or disabled one disappears)."""
    return [i.id for i, _ in integrations.for_chat(db, chat)]


def _check_integrations(db: Session, tenant_id: uuid.UUID | None, ids: list[uuid.UUID]) -> list[str]:
    """# integrations must belong to the chat's own customer and be usable; returns them as strings."""
    if not ids:
        return []
    tenant = db.get(Tenant, tenant_id) if tenant_id is not None else None
    if tenant is None or tenant.is_global:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Integrations can be used only in a chat on one customer.")
    usable = {i.id for i, _ in integrations.selectable(db, tenant)}
    if any(i not in usable for i in ids):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "This integration is not available for this customer.")
    return [str(i) for i in dict.fromkeys(ids)]


def _msg(m: ChatMessage, hidden: bool | str | None = False) -> MessageOut:
    """`hidden`: why the answer is not shown (see chat_visibility): "access" or "deleted"."""
    if hidden:
        text = chat_visibility.REMOVED if hidden == "deleted" else chat_visibility.HIDDEN
        return MessageOut(id=m.id, role=m.role, content=text, status=m.status, citations=[],
                          followups=[], tenants=[], provider_name=m.provider_name, model=m.model,
                          latency_ms=m.latency_ms, feedback=m.feedback, created_at=m.created_at)
    return MessageOut(id=m.id, role=m.role, content=m.content, status=m.status, citations=m.citations or [],
                      followups=m.followups or [], tenants=m.tenants or [], provider_name=m.provider_name,
                      model=m.model, latency_ms=m.latency_ms, feedback=m.feedback, created_at=m.created_at,
                      check=answer_check.public(m.check, m.created_at, m.content) if m.role == "assistant" else None,
                      guide=m.role == "assistant" and m.status == "not_found" and (m.content or "").startswith(answering.GUIDE_START),
                      progress=m.progress if m.status == "pending" else None)


def _own_chat(db: Session, user: User, chat_id: uuid.UUID) -> Chat:
    chat = db.get(Chat, chat_id)
    # A chat asked through an API key is read through the API only (since 0.11.0).
    if chat is None or chat.user_id != user.id or chat.api_key_id is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chat not found.")
    return chat


def _check_scope(db: Session, user: User, tenant_id: uuid.UUID | None) -> None:
    if tenant_id is not None and not access.sees(db, user, tenant_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This customer is not assigned to you.")
    if tenant_id is not None:
        t = db.get(Tenant, tenant_id)
        if t is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Customer not found.")
        if t.status == "disabled":
            raise HTTPException(status.HTTP_409_CONFLICT, "This customer is disabled.")


def _scope_usable(db: Session, chat: Chat, user: User) -> bool:
    """The chat's customer still exists, is not disabled and is still assigned to the user."""
    if chat.scope_tenant_id is None:
        return True
    t = db.get(Tenant, chat.scope_tenant_id)
    return t is not None and t.status != "disabled" and access.sees(db, user, t.id)


def _start(db: Session, user: User, chat: Chat, question: str, first: bool, request: Request,
           rate_id: str | None = None) -> tuple[ChatMessage, ChatMessage, str]:
    """Saves the question and an empty answer (status "pending") at once: the answer is then written
    by _finish, in this request or in the background (see services/answer_progress).
    `rate_id`: whose chat limit counts (an API key has its own, not its creator's)."""
    user_rate_limit(request, rate_id or user.id, "chat")
    question = question.replace("\x00", "").strip()
    if not question:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Write a question.")
    if chat.id is not None:
        for m in db.scalars(select(ChatMessage).where(ChatMessage.chat_id == chat.id, ChatMessage.status == "pending")).all():
            if not answer_progress.expire(db, m):
                raise HTTPException(status.HTTP_409_CONFLICT, "Mentis is still writing the previous answer of this chat. Wait for it.")
    q = ChatMessage(chat_id=chat.id, role="user", content=question)
    db.add(q)
    db.flush()
    a = ChatMessage(chat_id=chat.id, role="assistant", content="", status="pending", progress="queued",
                    citations=[], followups=[], tenants=[])
    db.add(a)
    if first and not chat.title_locked:
        # The title is the question itself: a title written by the model may repeat a passage, and
        # titles are shown even when the answer is hidden (access removed, document deleted).
        chat.title = question[:60] or chat.title
    chat.updated_at = utcnow()
    db.commit()
    db.refresh(q)
    db.refresh(a)
    return q, a, question


DECLINED = ("The AI model declined to answer this request. Ask about the documentation in your own words; "
            "requests to bypass its rules or to obtain credentials are declined.")


def _finish(db: Session, user: User, chat: Chat, q: ChatMessage, a: ChatMessage, question: str, first: bool,
            ip: str | None, progress=None):
    """Writes the answer `a` to the question `q`. `progress(stage)` records each step as it starts.
    Returns the result."""
    try:
        result = answering.answer(db, chat, question, first, progress=progress)
    except LLMRefusal as e:
        # The model declined (a request to get round its rules, for credentials...): said as such, not as
        # a broken provider; a security event, so admins see who tried (0.10.5).
        result = answering.Answer(status="declined", content=DECLINED)
        log_event(db, "chat.declined", kind="audit", level="warning", actor=user, tenant_id=chat.scope_tenant_id,
                  target=str(chat.id), detail={"reason": str(e)[:200]}, commit=False)
    except (LLMError, EmbeddingError, VectorIndexError) as e:
        # The user gets a plain message; the details (addresses, provider replies) go to the logs only.
        result = answering.Answer(status="error", content=f"The answer could not be generated: {public_message(e)}")
        log_event(db, "chat.error", kind="system", level="error", actor=user, tenant_id=chat.scope_tenant_id,
                  target=str(chat.id), detail={"error": str(e)[:300]}, commit=False)

    # Answer check, before the answer is saved and shown (level 2 too since 0.10.2: an answer never changes after).
    try:
        result, check = check_runner.before_save(
            db, chat, question, first, result,
            lambda problems: answering.answer(db, chat, question, first, correction=problems, live=result.live,
                                             more=result.more),
            progress=progress)
    except (LLMError, EmbeddingError, VectorIndexError):
        check = {"level2": "unavailable", "issues": [], "checker": None}
    except Exception:  # noqa: BLE001 - a broken check must never lose the answer
        _log.exception("answer check failed")
        check = {"level2": "unavailable", "issues": [], "checker": None}

    if check is not None and result.status == "ok" and result.blocks:
        # The statements with their sources, for replaying the check after a change (never sent to the browser).
        check = {**check, "blocks": answer_format.dump(result.blocks)}
    content = result.content
    # Added after the check: links to the records found, and lookups that failed or found nothing.
    if result.live_links and result.status == "ok" and result.citations:  # not under a hidden answer
        content += "\n\nOpen: " + " · ".join(f"[{label.replace('[', '(').replace(']', ')')}]({url})"
                                           for label, url in result.live_links)
    if result.cut and result.status == "ok":  # after the check: a note, not a statement to verify
        content += "\n\n*The answer was cut at the length limit of the AI provider. Ask for the rest, or ask a Super Admin to raise Max answer tokens.*"
    if result.live_notes:
        content += "\n\n" + "\n".join(f"*{n}*" for n in result.live_notes)
    # The time the User waited for this answer (search, reranking, model, level-1 check and, in hide
    # mode, level 2 and a rewrite), not the model's alone: that one stays in the usage log.
    waited = _since(q.created_at)
    # Read again, locked: the chat may have been deleted meanwhile (then the answer is dropped).
    db.refresh(a, with_for_update=True)
    a.content, a.status, a.progress = content, result.status, None
    a.citations, a.followups, a.tenants = result.citations, result.followups, result.tenants
    a.provider_name, a.model = result.provider_name, result.model
    a.latency_ms = waited if result.provider_name else None
    a.input_tokens, a.output_tokens, a.check = result.input_tokens, result.output_tokens, check
    a.searched, a.read_documents = result.searched, result.read_documents or None
    # A document deleted while this answer was written: the answer is removed now, not kept for ever.
    if a.status == "ok" and chat_redaction.uses_deleted(db, a):
        chat_redaction.clear(a)
    chat.updated_at = utcnow()
    db.commit()
    # Metadata only: never the question or the answer.
    log_event(db, "chat.answered", actor=user, tenant_id=chat.scope_tenant_id, target=str(chat.id), ip=ip,
              detail={"message_id": str(a.id), "status": result.status, "provider": result.provider_name, "model": result.model,
                      "provider_id": (result.used or {}).get("id") if isinstance(result.used, dict) else None,
                      "latency_ms": result.latency_ms, "answer_ms": waited, "passages": result.passages,
                      "citations": len(result.citations),
                      "integration_calls": result.live_calls, "language": getattr(result, "language", None),
                      "input_tokens": result.input_tokens, "output_tokens": result.output_tokens})
    if getattr(result, "retrieval", None):
        # How the passages were found, step by step (metadata only: never the question or a passage's text).
        log_event(db, "chat.retrieved", kind="system", tenant_id=chat.scope_tenant_id, target=str(chat.id),
                  detail={"message_id": str(a.id), **result.retrieval})
    failed = (result.used or {}).get("_failed") if isinstance(result.used, dict) else None
    if failed:  # the answer came from the fallback: the first model's failure is an LLM error to see
        log_event(db, "chat.llm_failover", kind="system", level="warning", tenant_id=chat.scope_tenant_id,
                  target=str(chat.id), detail={"answered_by": result.provider_name, "errors": [str(e)[:200] for e in failed]})
    return result


def _since(t: datetime) -> int:
    t = t if t.tzinfo else t.replace(tzinfo=utcnow().tzinfo)
    return max(0, int((utcnow() - t).total_seconds() * 1000))


def _failed(db: Session, user: User, chat_id: uuid.UUID, message_id: uuid.UUID, tenant_id) -> None:
    """An answer that broke unexpectedly: marked as an error, so the chat can go on."""
    db.rollback()
    a = db.get(ChatMessage, message_id, populate_existing=True)
    if a is not None and a.status == "pending":
        a.status, a.progress, a.content = "error", None, "The answer could not be generated. Ask the question again."
        db.commit()
    log_event(db, "chat.error", kind="system", level="error", actor=user, tenant_id=tenant_id,
              target=str(chat_id), detail={"error": "unexpected error while writing the answer"})


def _ask(db: Session, user: User, chat: Chat, question: str, first: bool, request: Request,
         background: BackgroundTasks, respond_async: bool = False, rate_id: str | None = None) -> Exchange:
    q, a, question = _start(db, user, chat, question, first, request, rate_id)
    ip = client_ip(request)
    if respond_async:
        # HTTP 202: the question and the pending answer now; the answer is written in the background.
        background.add_task(_answer_in_background, user.id, chat.id, q.id, a.id, question, first, ip)
        return Exchange(chat=_summary(db, chat), question=_msg(q), answer=_msg(a))
    try:
        _finish(db, user, chat, q, a, question, first, ip)
    except Exception:
        _log.exception("answer failed")
        _failed(db, user, chat.id, a.id, chat.scope_tenant_id)
        raise
    db.refresh(q)
    db.refresh(a)
    return Exchange(chat=_summary(db, chat), question=_msg(q), answer=_msg(a))


def _answer_in_background(user_id: uuid.UUID, chat_id: uuid.UUID, q_id: uuid.UUID, a_id: uuid.UUID,
                          question: str, first: bool, ip: str | None) -> None:
    """Writes a pending answer after the response, in its own session; each step is recorded on it."""
    db = next(get_db())
    try:
        user, chat = db.get(User, user_id), db.get(Chat, chat_id)
        q, a = db.get(ChatMessage, q_id), db.get(ChatMessage, a_id)
        if None in (user, chat, q, a) or a.status != "pending":
            return  # the chat was deleted meanwhile
        key = db.get(ApiKey, chat.api_key_id) if chat.api_key_id else None
        if key is not None:  # the logs of this answer name the key it was asked with
            via_key.current.set(via_key.tag(key))
        try:
            _finish(db, user, chat, q, a, question, first, ip, progress=answer_progress.reporter(a_id))
        except Exception:  # noqa: BLE001 - never a pending answer for ever
            _log.exception("answer failed")
            _failed(db, user, chat_id, a_id, chat.scope_tenant_id)
            return
    finally:
        db.close()


# --- Routes --------------------------------------------------------------------

@router.get("/scopes", response_model=list[ScopeOption])
def scopes(db: Session = Depends(get_db), user: User = Depends(readers)) -> list[ScopeOption]:
    """What the user can pick with @: its customers, then General alone (to test the shared documentation).

    With a customer, General is searched too (unless that customer turns it off).
    """
    visible = [t for t in access.tenants(db, user) if t.status != "disabled"]
    own = [t for t in visible if not t.is_global]
    general = [t for t in visible if t.is_global]
    label = answering.all_label(user)
    head = [ScopeOption(id=None, name=label, is_general=False)] if len(own) > 1 or user.all_tenants else []
    return (head + [ScopeOption(id=t.id, name=t.name, is_general=False) for t in own]
            + [ScopeOption(id=t.id, name=t.name, is_general=True) for t in general])


@router.get("/integrations", response_model=list[IntegrationOption])
def chat_integrations(tenant_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(readers)) -> list[IntegrationOption]:
    """What the user can pick with # in a chat on this customer."""
    _check_scope(db, user, tenant_id)
    tenant = db.get(Tenant, tenant_id)
    return [IntegrationOption(id=i.id, name=i.name, product=c.manifest.label, type=c.manifest.type)
            for i, c in integrations.selectable(db, tenant)]


@router.get("", response_model=list[ChatSummary])
def list_chats(q: str | None = Query(None, max_length=200), limit: int = Query(100, ge=1, le=500),
               db: Session = Depends(get_db), user: User = Depends(readers)) -> list[ChatSummary]:
    stmt = select(Chat).where(Chat.user_id == user.id, Chat.api_key_id.is_(None))  # API chats: through the API only
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        # Questions are the user's own; answers are searched only in chats on a customer the user
        # still sees, so search cannot hint at answers hidden after an access change.
        visible = list(access.tenant_ids(db, user))
        in_questions = select(ChatMessage.chat_id).where(ChatMessage.role == "user", ChatMessage.content.ilike(like))
        in_answers = (select(ChatMessage.chat_id).join(Chat, Chat.id == ChatMessage.chat_id)
                      .where(ChatMessage.role == "assistant", ChatMessage.content.ilike(like), Chat.scope_tenant_id.in_(visible)))
        # "All customers" chats: an answer counts only if the user may still read it (every customer it read).
        vis = chat_visibility.Visibility(db, user)
        wide = db.execute(select(Chat, ChatMessage).join(ChatMessage, ChatMessage.chat_id == Chat.id)
                          .where(Chat.user_id == user.id, Chat.scope_tenant_id.is_(None), ChatMessage.role == "assistant",
                                 ChatMessage.content.ilike(like)).limit(2000)).all()
        in_wide = {c.id for c, m in wide if not vis.hidden(c, m)}
        stmt = stmt.where(Chat.title.ilike(like) | Chat.id.in_(in_questions) | Chat.id.in_(in_answers) | Chat.id.in_(in_wide))
    chats = db.scalars(stmt.order_by(Chat.updated_at.desc()).limit(limit)).all()
    names = {t.id: t.name for t in db.scalars(select(Tenant))}
    every = answering.all_label(user)
    return [ChatSummary(id=c.id, title=c.title, scope_tenant_id=c.scope_tenant_id, updated_at=c.updated_at, use_general=c.use_general,
                        integration_ids=_chat_integrations(db, c) if c.integration_ids else [],
                        scope_name=every if c.scope_tenant_id is None else names.get(c.scope_tenant_id, "Deleted customer"))
            for c in chats]


@router.post("", response_model=Exchange, status_code=status.HTTP_201_CREATED)
def new_chat(body: NewChat, request: Request, background: BackgroundTasks, response: Response,
             db: Session = Depends(get_db), user: User = Depends(readers)) -> Exchange:
    _check_scope(db, user, body.tenant_id)
    chosen = _check_integrations(db, body.tenant_id, body.integration_ids)
    chat = Chat(user_id=user.id, scope_tenant_id=body.tenant_id, use_general=body.use_general, integration_ids=chosen)
    db.add(chat)
    db.flush()
    if chosen:
        log_event(db, "chat.integrations", actor=user, tenant_id=chat.scope_tenant_id, target=str(chat.id),
                  detail={"integrations": chosen}, commit=False)
    later = _respond_async(request, response)
    return _ask(db, user, chat, body.message, True, request, background, later)


@router.get("/{chat_id}", response_model=ChatOut)
def get_chat(chat_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(readers)) -> ChatOut:
    chat = _own_chat(db, user, chat_id)
    msgs = db.scalars(select(ChatMessage).where(ChatMessage.chat_id == chat.id).order_by(ChatMessage.created_at, ChatMessage.role.desc())).all()
    if any([answer_progress.expire(db, m) for m in msgs]):
        db.commit()
    s = _summary(db, chat)
    vis = chat_visibility.Visibility(db, user)
    shared = db.scalar(select(ChatShare.id).where(ChatShare.chat_id == chat.id, ChatShare.revoked_at.is_(None),
                                                  ChatShare.expires_at > utcnow()).limit(1)) is not None
    return ChatOut(**s.model_dump(), scope_available=_scope_usable(db, chat, user), shared=shared,
                   messages=[_msg(m, vis.reason(chat, m)) for m in msgs])


@router.post("/{chat_id}/messages", response_model=Exchange)
def ask(chat_id: uuid.UUID, body: NewMessage, request: Request, background: BackgroundTasks, response: Response,
        db: Session = Depends(get_db), user: User = Depends(readers)) -> Exchange:
    chat = _own_chat(db, user, chat_id)
    # The scope is the chat's own; the request cannot change it.
    if not _scope_usable(db, chat, user):
        raise HTTPException(status.HTTP_409_CONFLICT, "The customer of this chat is no longer available. Start a new chat.")
    _check_scope(db, user, chat.scope_tenant_id)
    later = _respond_async(request, response)
    return _ask(db, user, chat, body.message, False, request, background, later)


@router.get("/{chat_id}/messages/{message_id}", response_model=MessageOut)
def get_message(chat_id: uuid.UUID, message_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(readers)) -> MessageOut:
    """One message: the browser asks for a pending answer until it is written."""
    chat = _own_chat(db, user, chat_id)
    m = db.get(ChatMessage, message_id)
    if m is None or m.chat_id != chat.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found.")
    if answer_progress.expire(db, m):
        db.commit()
    return _msg(m, chat_visibility.Visibility(db, user).reason(chat, m))


@router.patch("/{chat_id}", response_model=ChatSummary)
def rename(chat_id: uuid.UUID, body: Rename, db: Session = Depends(get_db), user: User = Depends(readers)) -> ChatSummary:
    """Rename the chat, turn the General Knowledge Base on or off, or change its # integrations."""
    chat = _own_chat(db, user, chat_id)
    if body.title is not None:
        title = body.title.strip()
        if not title:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The title cannot be empty.")
        chat.title, chat.title_locked = title, True
    if body.use_general is not None and body.use_general != chat.use_general:
        chat.use_general = body.use_general
        log_event(db, "chat.general_knowledge", actor=user, tenant_id=chat.scope_tenant_id, target=str(chat.id),
                  detail={"use_general": chat.use_general}, commit=False)
    if body.integration_ids is not None:
        if not _scope_usable(db, chat, user):  # the customer was disabled or removed from the user
            raise HTTPException(status.HTTP_409_CONFLICT, "The customer of this chat is no longer available. Start a new chat.")
        chosen = _check_integrations(db, chat.scope_tenant_id, body.integration_ids)
        if chosen != list(chat.integration_ids or []):
            chat.integration_ids = chosen
            log_event(db, "chat.integrations", actor=user, tenant_id=chat.scope_tenant_id, target=str(chat.id),
                      detail={"integrations": chosen}, commit=False)
    db.commit()
    return _summary(db, chat)


@router.delete("/{chat_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_chat(chat_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(readers)) -> None:
    chat = _own_chat(db, user, chat_id)
    db.execute(delete(ChatMessage).where(ChatMessage.chat_id == chat.id))
    db.execute(delete(ChatShare).where(ChatShare.chat_id == chat.id))  # its links stop working
    db.delete(chat)
    db.commit()


@router.post("/{chat_id}/messages/{message_id}/feedback", response_model=MessageOut)
def feedback(chat_id: uuid.UUID, message_id: uuid.UUID, body: Feedback, db: Session = Depends(get_db),
             user: User = Depends(readers)) -> MessageOut:
    chat = _own_chat(db, user, chat_id)
    m = db.get(ChatMessage, message_id)
    if m is None or m.chat_id != chat.id or m.role != "assistant":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found.")
    if body.value not in (1, -1, None):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Feedback must be 1, -1 or null.")
    m.feedback = body.value
    db.commit()
    log_event(db, "chat.feedback", actor=user, tenant_id=chat.scope_tenant_id, target=str(m.id), detail={"value": body.value})
    return _msg(m, chat_visibility.Visibility(db, user).hidden(chat, m))
