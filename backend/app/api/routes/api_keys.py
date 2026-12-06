"""API keys page (since 0.11.0): Tenant Admins make keys on their customers, Super Admins platform keys.

A key never has more than its creator (see services/api_keys). Tenant Admins see and revoke the tenant
keys whose customers are all their own; Super Admins see every key and can revoke any of them
(an incident), but make only platform keys.
"""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, require_roles
from app.api.schemas import TenantRef, name_type
from app.core.db import get_db
from app.models import ApiKey, Role, User
from app.models.base import utcnow
from app.services import access, api_keys
from app.services.logs import log_event

router = APIRouter(prefix="/api-keys", tags=["api-keys"])
admins = require_roles(Role.TENANT_ADMIN, Role.SUPER_ADMIN)


class ScopeOut(BaseModel):
    id: str
    label: str
    description: str


class Options(BaseModel):
    kind: str                     # tenant | platform: what this person creates
    scopes: list[ScopeOut]
    lifetimes: list[int]          # days
    customers: list[TenantRef]    # what a tenant key may use (empty for platform keys)
    all_customers: bool           # "All my customers, also future ones" may be ticked


class KeyOut(BaseModel):
    id: uuid.UUID
    name: str
    prefix: str
    kind: str
    scopes: list[str]
    all_customers: bool
    customers: list[TenantRef]
    allowed_ips: list[str]
    created_at: datetime
    created_by: str | None
    expires_at: datetime
    last_used_at: datetime | None
    last_used_ip: str | None
    status: str                   # active | expired | revoked | suspended


class KeyIn(BaseModel):
    name: name_type(2, 80)
    scopes: list[str] = Field(min_length=1, max_length=10)
    customer_ids: list[uuid.UUID] = Field(default_factory=list, max_length=1000)
    all_customers: bool = False
    days: int = 90
    allowed_ips: list[str] = Field(default_factory=list, max_length=50)


class Created(BaseModel):
    key: KeyOut
    token: str  # shown once


def _out(db: Session, k: ApiKey, emails: dict | None = None) -> KeyOut:
    creator = db.get(User, k.created_by)
    return KeyOut(id=k.id, name=k.name, prefix=f"{api_keys.TOKEN_START}{k.prefix}", kind=k.kind, scopes=list(k.scopes or []),
                  all_customers=k.all_tenants, customers=[TenantRef(id=t.id, name=t.name, is_general=t.is_global) for t in k.tenants],
                  allowed_ips=list(k.allowed_ips or []), created_at=k.created_at, created_by=creator.email if creator else None,
                  expires_at=k.expires_at, last_used_at=k.last_used_at, last_used_ip=k.last_used_ip,
                  status=api_keys.status(k, creator))


@router.get("/options", response_model=Options)
def options(db: Session = Depends(get_db), user: User = Depends(admins)) -> Options:
    kind = api_keys.kind_for(user)
    scopes = [ScopeOut(id=s, label=label, description=d) for s, (label, d) in api_keys.scopes_for(kind).items()]
    customers = []
    if kind == "tenant":
        # The customers it administers (the General Knowledge Base only for those who manage it).
        customers = [TenantRef(id=t.id, name=t.name, is_general=t.is_global) for t in access.managed(db, user)
                     if t.status != "disabled"]
    return Options(kind=kind, scopes=scopes, lifetimes=list(api_keys.LIFETIMES), customers=customers,
                   all_customers=kind == "tenant" and user.all_tenants)


@router.get("", response_model=list[KeyOut])
def list_keys(db: Session = Depends(get_db), user: User = Depends(admins)) -> list[KeyOut]:
    return [_out(db, k) for k in api_keys.visible(db, user)]


@router.post("", response_model=Created, status_code=status.HTTP_201_CREATED)
def create_key(body: KeyIn, request: Request, db: Session = Depends(get_db), user: User = Depends(admins)) -> Created:
    try:
        key, token = api_keys.create(db, user, name=body.name, scopes=body.scopes, tenant_ids=set(body.customer_ids),
                                     all_tenants=body.all_customers, days=body.days, allowed_ips=body.allowed_ips)
    except PermissionError as e:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(e)) from None
    except api_keys.ApiKeyError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from None
    db.commit()
    db.refresh(key)
    log_event(db, "api_key.created", actor=user, target=key.name, ip=client_ip(request),
              detail={"api_key": {"id": str(key.id), "name": key.name, "prefix": key.prefix}, "kind": key.kind,
                      "scopes": key.scopes, "all_customers": key.all_tenants,
                      "customers": [t.name for t in key.tenants], "allowed_ips": key.allowed_ips,
                      "expires_at": key.expires_at.isoformat()})
    return Created(key=_out(db, key), token=token)


@router.post("/{key_id}/revoke", response_model=KeyOut)
def revoke_key(key_id: uuid.UUID, request: Request, db: Session = Depends(get_db), user: User = Depends(admins)) -> KeyOut:
    key = db.scalar(select(ApiKey).where(ApiKey.id == key_id).with_for_update())
    if key is None or not api_keys.manages(db, user, key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "API key not found.")
    if key.revoked_at is None:
        key.revoked_at, key.revoked_by = utcnow(), user.id
        db.commit()
        log_event(db, "api_key.revoked", actor=user, target=key.name, ip=client_ip(request),
                  detail={"api_key": {"id": str(key.id), "name": key.name, "prefix": key.prefix}, "kind": key.kind})
    return _out(db, key)
