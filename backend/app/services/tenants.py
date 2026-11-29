"""Tenant operations."""

import re
import unicodedata

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.models import Invitation, Tenant, User, user_tenants
from app.models.tenant import CHOICE_SETTINGS, DEFAULT_TENANT_SETTINGS, NUMBER_SETTINGS

ALLOWED_SETTINGS = set(DEFAULT_TENANT_SETTINGS)
# The General Knowledge Base is no customer: only its approval rule applies (every version needs approval).
GENERAL_SETTINGS = {"approval_by_another"}
STATUSES = {"active", "onboarding", "disabled"}


def slugify(name: str) -> str:
    # Accents are kept as their base letter ("Ünï" → "uni"), not dropped.
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))
    slug = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")
    return slug[:56] or "tenant"


def unique_slug(db: Session, name: str) -> str:
    base = slugify(name)
    slug, n = base, 2
    while db.scalar(select(Tenant.id).where(Tenant.slug == slug)) is not None:
        slug, n = f"{base}-{n}", n + 1
    return slug


def name_taken(db: Session, name: str, exclude_id=None) -> bool:
    q = select(Tenant.id).where(func.lower(Tenant.name) == name.lower())
    if exclude_id is not None:
        q = q.where(Tenant.id != exclude_id)
    return db.scalar(q) is not None


def check_setting(key: str, value) -> str | None:
    """Why a setting value is invalid, or None."""
    if key in NUMBER_SETTINGS:
        lo, hi = NUMBER_SETTINGS[key]
        if value is not None and (not isinstance(value, int) or isinstance(value, bool) or not lo <= value <= hi):
            return f"Setting {key} must be a number from {lo} to {hi}, or empty for the platform default."
        return None
    if key in CHOICE_SETTINGS:
        if value not in CHOICE_SETTINGS[key]:
            return f"Setting {key} must be one of: {', '.join(CHOICE_SETTINGS[key])}."
        return None
    if not isinstance(value, bool):
        return f"Setting {key} must be true or false."
    return None


def merge_settings(current: dict, changes: dict) -> dict:
    unknown = set(changes) - ALLOWED_SETTINGS
    if unknown:
        raise ValueError(f"Unknown settings: {', '.join(sorted(unknown))}")
    for key, value in changes.items():
        setting_error = check_setting(key, value)
        if setting_error:
            raise ValueError(setting_error)
    return {**DEFAULT_TENANT_SETTINGS, **current, **changes}


def user_count(db: Session, tenant: Tenant) -> int:
    """Users who see this tenant: ticked on their account, or with all customers."""
    ticked = select(user_tenants.c.user_id).where(user_tenants.c.tenant_id == tenant.id)
    return db.scalar(select(func.count()).select_from(User).where(
        User.role.in_(["tenant_admin", "analyst"]), (User.id.in_(ticked)) | User.all_tenants.is_(True))) or 0


def delete_tenant(db: Session, tenant: Tenant) -> None:
    """Remove a customer tenant and everything it owns.

    Documents, versions, pages, chunks and stored files go, and every chat scoped to it.
    Tenant admins of this tenant only are deleted with their chats; admins of other tenants too
    just lose this one. Pending invitations lose it, and are deleted when nothing is left.
    Its integrations (and their encrypted secrets) go too. Log events are kept (retention applies).
    """
    from app.models import Chat, ChatMessage, Integration
    from app.services import chat_redaction
    from app.services.versions import delete_tenant_documents

    # Answers in other users' "All customers" chats that read this customer's documentation.
    chat_redaction.redact(db, tenant_id=tenant.id)
    # Log events stay (retention applies) and keep naming the customer.
    from app.models import AuditEvent

    db.execute(update(AuditEvent).where(AuditEvent.tenant_id == tenant.id, AuditEvent.tenant_name.is_(None))
               .values(tenant_name=tenant.name))
    delete_tenant_documents(db, tenant.id)
    db.execute(delete(Integration).where(Integration.tenant_id == tenant.id))
    admins = list(db.scalars(select(User).where(User.id.in_(select(user_tenants.c.user_id).where(user_tenants.c.tenant_id == tenant.id)))))
    only_here = [u.id for u in admins if u.tenant_ids == {tenant.id}]
    gone = (Chat.scope_tenant_id == tenant.id) | Chat.user_id.in_(only_here)
    db.execute(delete(ChatMessage).where(ChatMessage.chat_id.in_(select(Chat.id).where(gone))))
    db.execute(delete(Chat).where(gone))
    tid = str(tenant.id)
    for inv in db.scalars(select(Invitation).where(Invitation.accepted_at.is_(None))):
        if tid in (inv.tenant_ids or []):
            left = [t for t in inv.tenant_ids if t != tid]
            if left:
                inv.tenant_ids = left
            else:
                db.delete(inv)
    for u in admins:
        if u.id in only_here:
            db.delete(u)
        else:
            u.tenants = [t for t in u.tenants if t.id != tenant.id]
    db.flush()
    tenant_id = tenant.id
    db.delete(tenant)
    db.commit()
    from app.services.versions import cleanup_tenant

    cleanup_tenant(tenant_id)  # files and vector collection, after the rows are gone
