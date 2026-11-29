"""User management.

Super-admins manage everyone. A tenant admin manages the tenant admins and analysts whose
customers it has all; it does not even see the others (customers must not learn about each other).
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, require_roles
from app.api.schemas import Name, TenantRef, UserOut
from app.core.db import get_db
from app.models import Chat, ChatMessage, Role, User, user_tenants
from app.services import access, sessions
from app.services import users as rules
from app.services.logs import log_event

router = APIRouter(prefix="/users", tags=["users"])
admins = require_roles(Role.SUPER_ADMIN, Role.TENANT_ADMIN)
super_admin = require_roles(Role.SUPER_ADMIN)


class UserAdminOut(UserOut):
    is_active: bool
    locked: bool
    manageable: bool = True


class MfaUpdate(BaseModel):
    required: bool


class UserUpdate(BaseModel):
    full_name: Name | None = None
    role: str | None = None
    tenant_ids: list[uuid.UUID] | None = None
    all_tenants: bool | None = None
    is_active: bool | None = None


def _out(u: User) -> UserAdminOut:
    return UserAdminOut(
        id=u.id, email=u.email, full_name=u.full_name, role=u.role,
        tenants=[TenantRef(id=t.id, name=t.name, is_general=t.is_global) for t in u.tenants], all_tenants=u.all_tenants,
        totp_enabled=u.totp_enabled, mfa_required=u.mfa_required, preferences=u.preferences or {}, is_active=u.is_active,
        locked=sessions.is_locked(u), manageable=True, can_manage_general=access.manages_general(u),
    )


def _target(db: Session, actor: User, user_id: uuid.UUID) -> User:
    target = db.get(User, user_id)
    if target is None or not rules.can_manage(db, actor, target):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found.")
    return target


@router.get("", response_model=list[UserAdminOut])
def list_users(tenant_id: uuid.UUID | None = None, db: Session = Depends(get_db), actor: User = Depends(admins)) -> list[UserAdminOut]:
    q = select(User).order_by(User.full_name)
    if tenant_id is not None:
        q = q.where(User.id.in_(select(user_tenants.c.user_id).where(user_tenants.c.tenant_id == tenant_id)) | User.all_tenants.is_(True))
    users = list(db.scalars(q))
    if actor.role == Role.TENANT_ADMIN.value:
        users = [u for u in users if rules.can_manage(db, actor, u)]
    return [_out(u) for u in users]


@router.patch("/{user_id}", response_model=UserAdminOut)
def update_user(user_id: uuid.UUID, body: UserUpdate, request: Request, db: Session = Depends(get_db), actor: User = Depends(admins)) -> UserAdminOut:
    target = _target(db, actor, user_id)
    changes: dict = {}

    if body.role is not None or body.tenant_ids is not None or body.all_tenants is not None:
        new_role = body.role or target.role
        content = new_role in rules.CONTENT_ROLES
        new_all = (body.all_tenants if body.all_tenants is not None else target.all_tenants) if content else False
        new_ids = (body.tenant_ids if body.tenant_ids is not None else list(target.tenant_ids)) if content else []
        demotes_self = new_role != target.role and not rules.is_last_super_admin(db, target)  # the last one: 400 below
        if target.id == actor.id and (actor.role != Role.SUPER_ADMIN.value or demotes_self):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You cannot change your own role or customers.")
        try:
            tenants = rules.check_role_assignment(db, actor, new_role, new_ids, new_all)
        except rules.RuleError as e:
            raise HTTPException(e.status, e.message) from None
        if new_role != target.role and rules.is_last_super_admin(db, target):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "There must be at least one active super-admin.")
        if new_role != target.role:
            changes["role"] = [target.role, new_role]
        old_names, new_names = sorted(t.name for t in target.tenants), sorted(t.name for t in tenants)
        if old_names != new_names:
            changes["tenants"] = [old_names, new_names]
        if new_all != target.all_tenants:
            changes["all_tenants"] = [target.all_tenants, new_all]
        target.role, target.tenants, target.all_tenants = new_role, tenants, new_all
        if "role" in changes and not target.mfa_required:
            # A new role starts with the authenticator again (set up at next sign-in).
            target.mfa_required = True
            changes["mfa_required"] = True

    if body.full_name is not None:
        changes["full_name"] = [target.full_name, body.full_name.strip()]
        target.full_name = body.full_name.strip()

    if body.is_active is not None and body.is_active != target.is_active:
        if not body.is_active and target.id == actor.id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot deactivate yourself.")
        if not body.is_active and rules.is_last_super_admin(db, target):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "There must be at least one active super-admin.")
        target.is_active = body.is_active
        changes["is_active"] = body.is_active

    db.commit()
    if changes.get("is_active") is False or {"role", "tenants", "all_tenants"} & changes.keys():
        sessions.revoke_all_sessions(db, target)
    log_event(db, "user.updated", actor=actor, tenant_id=rules.single_tenant(target), target=target.email, ip=client_ip(request), detail=changes)
    return _out(target)


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(user_id: uuid.UUID, request: Request, db: Session = Depends(get_db), actor: User = Depends(admins)) -> None:
    target = _target(db, actor, user_id)
    if target.id == actor.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot delete yourself.")
    if rules.is_last_super_admin(db, target):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "There must be at least one active super-admin.")
    email, tid = target.email, rules.single_tenant(target)
    sessions.revoke_all_sessions(db, target)
    chat_ids = select(Chat.id).where(Chat.user_id == target.id)
    db.execute(delete(ChatMessage).where(ChatMessage.chat_id.in_(chat_ids)))
    db.execute(delete(Chat).where(Chat.user_id == target.id))
    db.delete(target)
    db.commit()
    log_event(db, "user.deleted", level="warning", actor=actor, tenant_id=tid, target=email, ip=client_ip(request))


@router.post("/{user_id}/unlock", status_code=status.HTTP_204_NO_CONTENT)
def unlock(user_id: uuid.UUID, request: Request, db: Session = Depends(get_db), actor: User = Depends(admins)) -> None:
    """Clear a sign-in lockout (too many failed attempts) before it expires."""
    target = _target(db, actor, user_id)
    if not sessions.is_locked(target):
        raise HTTPException(status.HTTP_409_CONFLICT, "This account is not locked.")
    target.locked_until, target.failed_logins = None, 0
    db.commit()
    log_event(db, "user.unlocked", actor=actor, tenant_id=rules.single_tenant(target), target=target.email, ip=client_ip(request))


def _authenticator_target(db: Session, actor: User, user_id: uuid.UUID) -> User:
    """Super-admins act on anyone but themselves; a tenant admin only on the analysts it manages."""
    target = _target(db, actor, user_id)
    if target.id == actor.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot change your own authenticator: ask another administrator.")
    if actor.role != Role.SUPER_ADMIN.value and target.role != Role.ANALYST.value:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a super-admin can change the authenticator of an administrator.")
    return target


@router.post("/{user_id}/reset-2fa", status_code=status.HTTP_204_NO_CONTENT)
def reset_2fa(user_id: uuid.UUID, request: Request, db: Session = Depends(get_db), actor: User = Depends(admins)) -> None:
    """Remove the authenticator: the user sets it up again at next sign-in."""
    target = _authenticator_target(db, actor, user_id)
    target.totp_secret_enc, target.totp_enabled, target.totp_last_step = None, False, None
    db.commit()
    sessions.revoke_all_sessions(db, target)
    log_event(db, "user.mfa_reset", actor=actor, tenant_id=rules.single_tenant(target), target=target.email, ip=client_ip(request))


@router.put("/{user_id}/mfa", response_model=UserAdminOut)
def set_mfa(user_id: uuid.UUID, body: MfaUpdate, request: Request, db: Session = Depends(get_db),
            actor: User = Depends(admins)) -> UserAdminOut:
    """Require the authenticator, or let the user sign in with the password only. Never for a super-admin."""
    target = _authenticator_target(db, actor, user_id)
    if not body.required and target.role == Role.SUPER_ADMIN.value:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A super-admin always signs in with the authenticator.")
    if body.required == target.mfa_required:
        return _out(target)
    target.mfa_required = body.required
    # Either way the user starts from scratch: no stored authenticator, signed out everywhere.
    target.totp_secret_enc, target.totp_enabled, target.totp_last_step = None, False, None
    db.commit()
    sessions.revoke_all_sessions(db, target)
    log_event(db, "user.mfa_required" if body.required else "user.mfa_disabled", actor=actor,
              level="info" if body.required else "warning", tenant_id=rules.single_tenant(target),
              target=target.email, ip=client_ip(request))
    return _out(target)
