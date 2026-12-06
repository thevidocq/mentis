"""/api/v1/me and /api/v1/customers: what the calling key is and reaches."""

from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.api_key_auth import Caller, api_key
from app.api.schemas import TenantRef
from app.core.db import get_db

router = APIRouter(tags=["api v1"])


class MeOut(BaseModel):
    name: str
    kind: str
    scopes: list[str]
    expires_at: datetime
    customers: list[TenantRef]  # tenant keys: the customers the key reaches now


def _customers(db: Session, caller: Caller) -> list[TenantRef]:
    return [TenantRef(id=t.id, name=t.name, is_general=t.is_global) for t in caller.reach.tenants(db) if t.status != "disabled"]


@router.get("/me", response_model=MeOut)
def me(db: Session = Depends(get_db), caller: Caller = Depends(api_key(kind=None))) -> MeOut:
    k = caller.key
    customers = _customers(db, caller) if k.kind == "tenant" else []
    return MeOut(name=k.name, kind=k.kind, scopes=list(k.scopes), expires_at=k.expires_at, customers=customers)


@router.get("/customers", response_model=list[TenantRef])
def customers(db: Session = Depends(get_db), caller: Caller = Depends(api_key())) -> list[TenantRef]:
    return _customers(db, caller)
