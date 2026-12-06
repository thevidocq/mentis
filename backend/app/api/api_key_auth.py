"""Authentication by API key for /api/v1 (since 0.11.0).

`Authorization: Bearer mts_...` only: the session cookie is never read here, so a page cannot make
a browser call /api/v1 on someone's behalf. Every refusal says the same ("Invalid API key.") to the
caller; the reason (revoked, expired, address, creator disabled) goes to the logs for known keys.
Failed attempts count against the per-address limit of the sign-in endpoints; a key's calls against
its own limit (`MENTIS_API_RATE_PER_MINUTE`).
"""

from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import client_ip
from app.core import via_key
from app.core.db import get_db
from app.core.ratelimit import user_rate_limit
from app.models import ApiKey, User
from app.services import api_keys
from app.services.logs import log_event


@dataclass
class Caller:
    key: ApiKey
    creator: User  # the key acts for its creator, within the key's customers and permissions

    @property
    def reach(self) -> api_keys.Reach:
        return api_keys.Reach(self.key, self.creator)

    @property
    def rate_id(self) -> str:
        return f"key:{self.key.id}"


def _denied(request: Request) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid API key.", headers={"WWW-Authenticate": "Bearer"})


def _count_failure(request: Request) -> None:
    limiter = getattr(request.app.state, "auth_limiter", None)
    wait = limiter.hit(f"apikey:{client_ip(request) or 'unknown'}") if limiter is not None else None
    if wait is not None:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Wait a minute and try again.",
                            headers={"Retry-After": str(int(wait) + 1)})


def api_key(*scopes: str, kind: str | None = "tenant") -> Callable[..., Caller]:
    """Dependency: the calling key, which must be of `kind` (any, if None) and have one of `scopes` (any, if none)."""

    async def guard(request: Request, db: Session = Depends(get_db)) -> Caller:
        # async: the key set here in the context reaches the endpoint and its log events.
        header = request.headers.get("authorization", "")
        if not header[:7].lower() == "bearer ":
            raise _denied(request)
        ip = client_ip(request)
        try:
            key, creator = api_keys.authenticate(db, header[7:].strip(), ip)
        except api_keys.Unauthorized as e:
            _count_failure(request)
            if e.key is not None:  # a real key refused: who should know
                log_event(db, "api_key.denied", level="warning", actor_email=None, target=e.key.name, ip=ip,
                          detail={"api_key": via_key.tag(e.key), "reason": e.reason})
            raise _denied(request) from None
        via_key.current.set(via_key.tag(key))
        user_rate_limit(request, f"key:{key.id}", "api")
        if kind is not None and key.kind != kind:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"This needs a {kind} key.")
        if scopes and not set(scopes) & set(key.scopes):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"This key does not have the permission {' or '.join(scopes)}.")
        return Caller(key, creator)

    return guard
