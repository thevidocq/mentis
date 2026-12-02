"""Customer settings in "All customers" chats.

A chat on several customers has no settings of its own, so it takes them from the customers it
searches, never looser than any of them:

- the answer check runs in the strictest mode among them (hide > warn > off);
- the checker is the one they all use; when they differ, the platform's default checker;
- the search planner likewise (services/search_plan);
- the answering model is the one they all use; a customer that chose its own AI model (its data
  goes only to that provider) is searched only when that model writes the answer: otherwise it is
  left out, and the answer says so.
"""

from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.models import Tenant
from app.services import answer_check
from app.services.llm_config import _get, checker_for, default_provider, planner_for, provider_config

_STRICT = {"off": 0, "warn": 1, "hide": 2}


def check_mode(customers: list[Tenant]) -> str:
    modes = [answer_check.mode_of(t.settings) for t in customers if not t.is_global]
    return max(modes, key=lambda m: _STRICT.get(m, 1)) if modes else answer_check.mode_of(None)


def checker(db: Session, customers: list[Tenant], used: dict | None) -> dict | None:
    own = [t for t in customers if not t.is_global]
    cfgs = [checker_for(db, t, used) for t in own]
    ids = {c.get("id") if c else None for c in cfgs}
    if cfgs and len(ids) == 1 and cfgs[0] is not None:
        limits = {(t.settings or {}).get("check_max_tokens") for t in own}
        limit = limits.pop() if len(limits) == 1 else None
        return {**cfgs[0], "check_max_tokens": limit} if limit else cfgs[0]
    return checker_for(db, None, used)


def planner(db: Session, customers: list[Tenant], used: dict | None) -> dict | None:
    """The search planner they all use; when they differ, the platform's default planner (else the
    answering model). A customer with its own model is searched only when that model answers."""
    cfgs = [planner_for(db, t, used) for t in customers if not t.is_global]
    ids = {c.get("id") if c else None for c in cfgs}
    if cfgs and len(ids) == 1 and cfgs[0] is not None:
        return cfgs[0]
    return planner_for(db, None, used)


@dataclass
class Answering:
    primary: dict | None
    fallback: dict | None
    left_out: list[Tenant] = field(default_factory=list)  # customers with their own model, not searched


def answering(db: Session, customers: list[Tenant]) -> Answering:
    own = [t for t in customers if not t.is_global]
    chosen = {str((t.settings or {}).get("llm_provider_id") or "") for t in own}
    if len(chosen) == 1 and "" not in chosen:
        # Every customer chose the same model: it answers, nobody is left out.
        p = _get(db, chosen.pop())
        fb = _get(db, (own[0].settings or {}).get("llm_fallback_id"))
        if p is not None:
            same_fb = all(str((t.settings or {}).get("llm_fallback_id") or "") == str(fb.id if fb else "") for t in own)
            return Answering(provider_config(p), provider_config(fb) if fb and same_fb and fb.id != p.id else None)
    default = default_provider(db)
    left = [t for t in own if (t.settings or {}).get("llm_provider_id")
            and (default is None or str((t.settings or {}).get("llm_provider_id")) != str(default.id))]
    return Answering(provider_config(default) if default else None, None, left)


def left_out_note(left: list[Tenant]) -> str | None:
    if not left:
        return None
    names = ", ".join(t.name for t in left[:5]) + (f" and {len(left) - 5} more" if len(left) > 5 else "")
    return (f"Not searched: {names} (its documentation goes only to the AI model it chose). "
            "Ask in a chat on that customer.")
