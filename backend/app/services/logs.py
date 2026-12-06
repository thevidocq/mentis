"""Writes events to the single Logs section (audit + system)."""

import logging
import uuid

from sqlalchemy.orm import Session

from app.core import via_key
from app.models import AuditEvent, User
from app.models.base import utcnow

_log = logging.getLogger("mentis")


def _only_tenant(actor: User | None) -> uuid.UUID | None:
    if actor is None or actor.role == "super_admin" or actor.all_tenants:
        return None
    ids = {t.id for t in actor.tenants if not t.is_global}
    return next(iter(ids)) if len(ids) == 1 else None


def _tenant_name(db: Session, tenant_id: uuid.UUID | None) -> str | None:
    if tenant_id is None:
        return None
    from app.models import Tenant

    try:
        t = db.get(Tenant, tenant_id)
    except Exception:  # noqa: BLE001 - a log line never fails the action it records
        return None
    return t.name if t is not None else None


def log_event(
    db: Session,
    action: str,
    *,
    kind: str = "audit",
    level: str = "info",
    actor: User | None = None,
    actor_email: str | None = None,
    tenant_id: uuid.UUID | None = None,
    target: str | None = None,
    ip: str | None = None,
    detail: dict | None = None,
    commit: bool = True,
    tenant_name: str | None = None,
) -> AuditEvent:
    tid = tenant_id if tenant_id is not None else _only_tenant(actor)
    key = via_key.current.get()
    if key is not None and "api_key" not in (detail or {}):
        detail = {**(detail or {}), "api_key": key}  # done through an API key, not in the app
    event = AuditEvent(
        ts=utcnow(),
        kind=kind,
        level=level,
        action=action,
        actor_user_id=actor.id if actor else None,
        actor_email=actor.email if actor else actor_email,
        tenant_id=tid,
        tenant_name=tenant_name or _tenant_name(db, tid),
        target=target,
        ip=ip,
        detail=detail or {},
    )
    db.add(event)
    if commit:
        db.commit()
    # Mirror to stdout so `docker compose logs` shows it, and to the SIEM when syslog is on.
    _log.info("%s %s actor=%s target=%s", kind, action, event.actor_email, target)
    from app.services.syslog import forwarder

    forwarder.submit(db, event)
    return event
