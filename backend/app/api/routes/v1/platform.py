"""/api/v1/platform: platform keys (Super Admins). Never customer content, as Super Admins themselves."""

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.api_key_auth import Caller, api_key
from app.api.routes import logs as app_logs
from app.api.routes import platform as app_platform
from app.api.routes import tenants as app_tenants
from app.api.routes.logs import Filters, LogPage
from app.api.routes.tenants import TenantCreate, TenantOut, TenantUpdate
from app.api.schemas import name_type
from app.core.db import get_db

router = APIRouter(prefix="/platform", tags=["api v1"])


class CustomerChange(BaseModel):
    name: name_type(2, 120) | None = None
    status: str | None = None  # active | onboarding | disabled


@router.get("/status")
def service_status(db: Session = Depends(get_db), caller: Caller = Depends(api_key("status:read", kind="platform"))) -> dict:
    return app_platform.platform_status(db, caller.creator)


@router.get("/logs", response_model=LogPage)
def logs(f: Filters = Depends(app_logs.filters), limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
         db: Session = Depends(get_db), caller: Caller = Depends(api_key("logs:read", kind="platform"))) -> LogPage:
    return app_logs.list_logs(f, limit, offset, db, caller.creator)


@router.get("/customers", response_model=list[TenantOut])
def customers(db: Session = Depends(get_db), caller: Caller = Depends(api_key("customers:read", "customers:write", kind="platform"))) -> list[TenantOut]:
    return app_tenants.list_tenants(db, caller.creator)


@router.post("/customers", response_model=TenantOut, status_code=status.HTTP_201_CREATED)
def create_customer(body: TenantCreate, request: Request, db: Session = Depends(get_db),
                    caller: Caller = Depends(api_key("customers:write", kind="platform"))) -> TenantOut:
    return app_tenants.create_tenant(body, request, db, caller.creator)


@router.patch("/customers/{customer_id}", response_model=TenantOut)
def change_customer(customer_id: uuid.UUID, body: CustomerChange, request: Request, db: Session = Depends(get_db),
                    caller: Caller = Depends(api_key("customers:write", kind="platform"))) -> TenantOut:
    """Name and status only: settings stay in the app."""
    return app_tenants.update_tenant(customer_id, TenantUpdate(name=body.name, status=body.status), request, db, caller.creator)
