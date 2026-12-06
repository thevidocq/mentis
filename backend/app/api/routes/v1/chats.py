"""/api/v1/chats: questions through an API key.

A chat asked with a key belongs to that key: it searches only the key's customers (services/answer,
scope_tenants), is read only through the API with the same key, and never shows in the creator's
chat list. Answers are the app's: sources, follow-ups and the answer check. An answer takes from
seconds to minutes: send `Prefer: respond-async` to get 202 at once and poll the answer.
"""

import uuid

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
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.api_key_auth import Caller, api_key
from app.api.routes import chats as app_chats
from app.api.routes.chats import (
    MAX_QUESTION,
    ChatOut,
    ChatSummary,
    Exchange,
    MessageOut,
)
from app.core.db import get_db
from app.models import Chat, ChatMessage, Tenant
from app.services import answer_progress, chat_visibility

router = APIRouter(prefix="/chats", tags=["api v1"])


class AskIn(BaseModel):
    customer_id: uuid.UUID | None = None  # None: every customer of the key
    question: str = Field(min_length=1, max_length=MAX_QUESTION)
    use_general: bool = True              # also the General Knowledge Base, unless the customer turned it off


class FollowUpIn(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION)


def _check_customer(db: Session, caller: Caller, tenant_id: uuid.UUID | None) -> None:
    if tenant_id is None:
        return
    t = db.get(Tenant, tenant_id)
    if t is None or not caller.reach.sees(db, tenant_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Customer not found.")
    if t.status == "disabled":
        raise HTTPException(status.HTTP_409_CONFLICT, "This customer is disabled.")


def _key_chat(db: Session, caller: Caller, chat_id: uuid.UUID) -> Chat:
    chat = db.get(Chat, chat_id)
    if chat is None or chat.api_key_id != caller.key.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chat not found.")
    return chat


def _visibility(db: Session, caller: Caller) -> chat_visibility.Visibility:
    return chat_visibility.Visibility(db, caller.creator, only=caller.reach.tenant_ids(db))


def _usable(db: Session, caller: Caller, chat: Chat) -> bool:
    if chat.scope_tenant_id is None:
        return True
    t = db.get(Tenant, chat.scope_tenant_id)
    return t is not None and t.status != "disabled" and caller.reach.sees(db, t.id)


@router.post("", response_model=Exchange, status_code=status.HTTP_201_CREATED)
def ask_new(body: AskIn, request: Request, background: BackgroundTasks, response: Response,
            db: Session = Depends(get_db), caller: Caller = Depends(api_key("chat:ask"))) -> Exchange:
    _check_customer(db, caller, body.customer_id)
    chat = Chat(user_id=caller.creator.id, scope_tenant_id=body.customer_id, use_general=body.use_general,
                integration_ids=[], api_key_id=caller.key.id)
    db.add(chat)
    db.flush()
    later = app_chats._respond_async(request, response)
    return app_chats._ask(db, caller.creator, chat, body.question, True, request, background, later, rate_id=caller.rate_id)


@router.post("/{chat_id}/messages", response_model=Exchange)
def ask_more(chat_id: uuid.UUID, body: FollowUpIn, request: Request, background: BackgroundTasks, response: Response,
             db: Session = Depends(get_db), caller: Caller = Depends(api_key("chat:ask"))) -> Exchange:
    chat = _key_chat(db, caller, chat_id)
    if not _usable(db, caller, chat):
        raise HTTPException(status.HTTP_409_CONFLICT, "This chat's customer is no longer available to this key.")
    later = app_chats._respond_async(request, response)
    return app_chats._ask(db, caller.creator, chat, body.question, False, request, background, later, rate_id=caller.rate_id)


@router.get("/{chat_id}/messages/{message_id}", response_model=MessageOut)
def get_message(chat_id: uuid.UUID, message_id: uuid.UUID, db: Session = Depends(get_db),
                caller: Caller = Depends(api_key("chat:ask", "chat:read"))) -> MessageOut:
    """One answer: poll it until `status` is no longer "pending"."""
    chat = _key_chat(db, caller, chat_id)
    m = db.scalar(select(ChatMessage).where(ChatMessage.id == message_id, ChatMessage.chat_id == chat.id))
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found.")
    if answer_progress.expire(db, m):
        db.commit()
    return app_chats._msg(m, _visibility(db, caller).reason(chat, m))


@router.get("", response_model=list[ChatSummary])
def list_chats(limit: int = Query(50, ge=1, le=500), db: Session = Depends(get_db),
               caller: Caller = Depends(api_key("chat:read"))) -> list[ChatSummary]:
    rows = db.scalars(select(Chat).where(Chat.api_key_id == caller.key.id).order_by(Chat.updated_at.desc()).limit(limit)).all()
    return [app_chats._summary(db, c) for c in rows]


@router.get("/{chat_id}", response_model=ChatOut)
def get_chat(chat_id: uuid.UUID, db: Session = Depends(get_db), caller: Caller = Depends(api_key("chat:read"))) -> ChatOut:
    chat = _key_chat(db, caller, chat_id)
    msgs = db.scalars(select(ChatMessage).where(ChatMessage.chat_id == chat.id)
                      .order_by(ChatMessage.created_at, ChatMessage.role.desc())).all()
    if any([answer_progress.expire(db, m) for m in msgs]):  # noqa: C419 - every pending answer is checked
        db.commit()
    vis = _visibility(db, caller)
    return ChatOut(**app_chats._summary(db, chat).model_dump(), scope_available=_usable(db, caller, chat), shared=False,
                   messages=[app_chats._msg(m, vis.reason(chat, m)) for m in msgs])
