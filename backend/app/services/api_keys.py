"""API keys (since 0.11.0): creating, checking and scoping the keys other products use.

A key acts for the person who created it and never has more than that person has now:
- a **tenant key** (Tenant Admin) works only on the customers ticked for it (or all the creator's
  customers, also future ones) that the creator still has, with the permissions ticked for it;
- a **platform key** (Super Admin) has platform permissions only, never customer content, as
  Super Admins themselves.
A key stops working when it expires, is revoked, its creator is disabled or changes role, or the
call comes from an address outside its allowed networks. The token is shown once; the database
keeps its SHA-256 only, and the prefix to find it.
"""

import hmac
import ipaddress
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_token
from app.models import ApiKey, Role, Tenant, User
from app.models.base import utcnow
from app.services import access

TOKEN_START = "mts_"

# Permission -> (label, description). Tenant keys take the first group, platform keys the second.
TENANT_SCOPES = {
    "chat:ask": ("Ask questions", "Answer, sources and the answer check"),
    "chat:read": ("Read chats", "Only the chats made with this key"),
    "documents:read": ("Read documents", "List and download documents"),
    "documents:write": ("Upload documents", "New versions follow the customer's approval rule, as in the app"),
}
PLATFORM_SCOPES = {
    "status:read": ("Read service status", "The Service status page"),
    "logs:read": ("Read logs", "Audit and system logs"),
    "customers:read": ("Read customers", "The list of customers"),
    "customers:write": ("Manage customers", "Create customers, rename, enable and disable them"),
}
LIFETIMES = (30, 90, 180, 365)  # days
MAX_NETWORKS = 20
USE_WRITE_EVERY = timedelta(minutes=1)  # "last used" is written at most once a minute per key


class ApiKeyError(ValueError):
    """A key that cannot be created as asked (the message is for the person creating it)."""


class Unauthorized(Exception):
    """A token that does not open anything. `reason` goes to the logs, never to the caller."""

    def __init__(self, reason: str, key: ApiKey | None = None):
        super().__init__(reason)
        self.reason, self.key = reason, key


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def kind_for(user: User) -> str | None:
    """Tenant Admins make tenant keys, Super Admins platform keys, Users none."""
    return {Role.TENANT_ADMIN.value: "tenant", Role.SUPER_ADMIN.value: "platform"}.get(user.role)


def scopes_for(kind: str) -> dict:
    return TENANT_SCOPES if kind == "tenant" else PLATFORM_SCOPES


def networks(values: list[str]) -> list[str]:
    """Allowed source networks, normalised ("10.20.0.5" -> "10.20.0.5/32"); refuses anything else."""
    out: list[str] = []
    for v in values:
        v = (v or "").strip()
        if not v:
            continue
        try:
            out.append(str(ipaddress.ip_network(v, strict=False)))
        except ValueError:
            raise ApiKeyError(f"Not an IP address or network: {v[:60]}") from None
    if len(out) > MAX_NETWORKS:
        raise ApiKeyError(f"At most {MAX_NETWORKS} allowed networks.")
    return list(dict.fromkeys(out))


def create(db: Session, actor: User, *, name: str, scopes: list[str], tenant_ids: set[uuid.UUID],
           all_tenants: bool, days: int, allowed_ips: list[str]) -> tuple[ApiKey, str]:
    """A new key and its token (returned once, never stored)."""
    kind = kind_for(actor)
    if kind is None:
        raise PermissionError("Only Tenant Admins and Super Admins create API keys.")
    allowed = scopes_for(kind)
    chosen = list(dict.fromkeys(scopes))
    if not chosen:
        raise ApiKeyError("Choose at least one permission.")
    if any(s not in allowed for s in chosen):
        raise ApiKeyError("A permission is not available for this key.")
    if days not in LIFETIMES:
        raise ApiKeyError("Choose how long the key lasts.")
    tenants: list[Tenant] = []
    if kind == "tenant":
        if not all_tenants and not tenant_ids:
            raise ApiKeyError("Choose at least one customer.")
        # Only what the creator has itself, as for inviting a person (the General Knowledge Base
        # only for those who manage it).
        if not access.covers(db, actor, set(tenant_ids), all_tenants):
            raise PermissionError("A key can use only your own customers.")
        if not all_tenants:
            tenants = list(db.scalars(select(Tenant).where(Tenant.id.in_(tenant_ids))))
            if len(tenants) != len(set(tenant_ids)):
                raise ApiKeyError("Customer not found.")
    elif tenant_ids or all_tenants:
        raise ApiKeyError("Platform keys have no customers.")
    prefix = secrets.token_urlsafe(6).replace("-", "x").replace("_", "y")
    secret = secrets.token_urlsafe(32)
    token = f"{TOKEN_START}{prefix}.{secret}"
    key = ApiKey(name=name, prefix=prefix, secret_hash=hash_token(token), kind=kind, created_by=actor.id,
                 scopes=chosen, all_tenants=kind == "tenant" and all_tenants, tenants=tenants,
                 allowed_ips=networks(allowed_ips), expires_at=utcnow() + timedelta(days=days))
    db.add(key)
    db.flush()
    return key, token


def visible(db: Session, actor: User) -> list[ApiKey]:
    """Super Admins see every key (to revoke one in an incident); a Tenant Admin sees the tenant keys
    whose customers are all its own, as for people."""
    rows = list(db.scalars(select(ApiKey).order_by(ApiKey.created_at.desc())))
    if actor.role == Role.SUPER_ADMIN.value:
        return rows
    if actor.role != Role.TENANT_ADMIN.value:
        return []
    return [k for k in rows if k.kind == "tenant" and access.covers(db, actor, k.tenant_ids, k.all_tenants)]


def manages(db: Session, actor: User, key: ApiKey) -> bool:
    return key in visible(db, actor)


def status(key: ApiKey, creator: User | None, now: datetime | None = None) -> str:
    """active | expired | revoked | suspended (the creator is disabled or no longer in its role)."""
    now = now or utcnow()
    if key.revoked_at is not None:
        return "revoked"
    if _aware(key.expires_at) <= now:
        return "expired"
    if creator is None or not creator.is_active or kind_for(creator) != key.kind:
        return "suspended"
    return "active"


def _ip_allowed(key: ApiKey, ip: str | None) -> bool:
    if not key.allowed_ips:
        return True
    try:
        addr = ipaddress.ip_address(ip or "")
    except ValueError:
        return False
    return any(addr in ipaddress.ip_network(n, strict=False) for n in key.allowed_ips)


def authenticate(db: Session, token: str, ip: str | None) -> tuple[ApiKey, User]:
    """The key and its creator, or Unauthorized. Every failure looks the same to the caller."""
    if not token.startswith(TOKEN_START) or "." not in token:
        raise Unauthorized("malformed")
    prefix = token[len(TOKEN_START):].split(".", 1)[0]
    key = db.scalar(select(ApiKey).where(ApiKey.prefix == prefix))
    if key is None or not hmac.compare_digest(key.secret_hash, hash_token(token)):
        raise Unauthorized("unknown")
    creator = db.get(User, key.created_by)
    state = status(key, creator)
    if state != "active":
        raise Unauthorized(state, key)
    if not _ip_allowed(key, ip):
        raise Unauthorized("address not allowed", key)
    now = utcnow()
    if key.last_used_at is None or now - _aware(key.last_used_at) >= USE_WRITE_EVERY or key.last_used_ip != ip:
        key.last_used_at, key.last_used_ip = now, (ip or "")[:64] or None
        db.commit()
    return key, creator


# --- What a tenant key may reach ------------------------------------------------------

@dataclass
class Reach:
    """The customers a tenant key reaches now: the ones ticked (or all) that its creator still has."""
    key: ApiKey
    creator: User

    def _ticked(self, tenant_id: uuid.UUID) -> bool:
        return self.key.all_tenants or tenant_id in self.key.tenant_ids

    def tenants(self, db: Session) -> list[Tenant]:
        """Readable customers, with the General Knowledge Base, which everyone reads (chat)."""
        return [t for t in access.tenants(db, self.creator) if t.is_global or self._ticked(t.id)]

    def tenant_ids(self, db: Session) -> set[uuid.UUID]:
        return {t.id for t in self.tenants(db)}

    def sees(self, db: Session, tenant_id: uuid.UUID) -> bool:
        return tenant_id in self.tenant_ids(db)

    def administers(self, db: Session, tenant_id: uuid.UUID) -> bool:
        """Documents: the customer must be ticked for the key (the General Knowledge Base explicitly)
        and administered by its creator."""
        if not access.administers(db, self.creator, tenant_id):
            return False
        if access.is_general(db, tenant_id):
            return tenant_id in self.key.tenant_ids
        return self._ticked(tenant_id)


def reach_of(db: Session, chat_key_id: uuid.UUID | None) -> Reach | None:
    """The reach of the key a chat was asked with (None: an app chat)."""
    if chat_key_id is None:
        return None
    key = db.get(ApiKey, chat_key_id)
    creator = db.get(User, key.created_by) if key is not None else None
    if key is None or creator is None:
        return None
    return Reach(key, creator)


def chat_tenant_ids(db: Session, chat) -> set[uuid.UUID] | None:
    """The customers an API chat may still read (None for an app chat: the owner's own access)."""
    if getattr(chat, "api_key_id", None) is None:
        return None
    reach = reach_of(db, chat.api_key_id)
    return reach.tenant_ids(db) if reach is not None else set()
