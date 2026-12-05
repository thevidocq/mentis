"""LLM usage per customer and provider, from the chat.answered, chat.checked, chat.search_planned and
integration.planned log events (metadata only).

Answer checks (level 2) are rows of their own, "<checker> · answer check": one per checked answer.
Choosing integration lookups (#) too: "<provider> · integration lookups", one per question.
Planning more searches too (services/search_plan): "<planner> · search planning", one per question.

Usage follows log retention: events older than the log retention period are gone.
"""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEvent, LlmProvider, Tenant


def _price(providers: dict[str, LlmProvider], name: str | None) -> tuple[float | None, float | None]:
    p = providers.get(name or "")
    if p is None:
        return None, None
    o = p.options or {}
    return o.get("price_in"), o.get("price_out")


def usage(db: Session, since: datetime, until: datetime, tenant_ids: set[uuid.UUID] | None = None) -> dict:
    """Rows per (customer, provider). tenant_ids restricts to those customers (Tenant Admins)."""
    stmt = select(AuditEvent).where(AuditEvent.action.in_(("chat.answered", "chat.checked", "chat.search_planned", "integration.planned")), AuditEvent.ts >= since, AuditEvent.ts < until)
    if tenant_ids is not None:
        stmt = stmt.where(AuditEvent.tenant_id.in_(tenant_ids))
    names = {t.id: t.name for t in db.scalars(select(Tenant))}
    providers = {p.name: p for p in db.scalars(select(LlmProvider))}
    by_id = {str(p.id): p for p in providers.values()}
    rows: dict[tuple, dict] = {}
    for e in db.scalars(stmt):
        d = e.detail or {}
        check = e.action != "chat.answered"  # a side call (answer check, integration lookups), not a question
        if check and not d.get("provider"):
            continue  # level 1 only: no model was called
        customer = "All customers" if e.tenant_id is None else names.get(e.tenant_id) or (
            f"{e.tenant_name} (deleted)" if e.tenant_name else "Deleted customer")
        side = {"integration.planned": "integration lookups", "chat.search_planned": "search planning"}.get(e.action, "answer check")
        # The provider by id when the event has it: a renamed provider keeps its history and prices.
        current = by_id.get(str(d.get("provider_id"))) if d.get("provider_id") else None
        pname = current.name if current is not None else d.get("provider")
        none = "— (error)" if d.get("status") == "error" else "—"
        label = f"{pname} · {side}" if check else (pname or none)
        key = (customer, label)
        r = rows.setdefault(key, {"customer": customer, "tenant_id": str(e.tenant_id) if e.tenant_id else None,
                                  "provider": label, "price_of": pname, "check": check, "questions": 0, "answered": 0,
                                  "not_found": 0, "errors": 0, "input_tokens": 0, "output_tokens": 0,
                                  "latency_total": 0, "latency_n": 0})
        r["questions"] += 1
        status = d.get("status")
        if not check:
            # A declined question (0.10.5) was not answered, and no provider failed: counted with "not found".
            r["answered" if status == "ok" else "not_found" if status in ("not_found", "declined") else "errors"] += 1
        r["input_tokens"] += d.get("input_tokens") or 0
        r["output_tokens"] += d.get("output_tokens") or 0
        if d.get("latency_ms"):
            r["latency_total"] += d["latency_ms"]
            r["latency_n"] += 1
    out = []
    for r in rows.values():
        pin, pout = _price(providers, r.pop("price_of"))
        cost = None
        if pin is not None or pout is not None:
            cost = round(r["input_tokens"] / 1e6 * (pin or 0) + r["output_tokens"] / 1e6 * (pout or 0), 4)
        n = r.pop("latency_n")
        total = r.pop("latency_total")
        out.append({**r, "avg_latency_ms": round(total / n) if n else None, "cost_usd": cost})
    out.sort(key=lambda r: (-r["questions"], r["customer"]))
    totals = {k: sum(r[k] for r in out if not r["check"]) for k in ("questions", "answered", "not_found", "errors")}
    totals["checks"] = sum(r["questions"] for r in out if r["check"] and r["provider"].endswith("· answer check"))
    totals.update({k: sum(r[k] for r in out) for k in ("input_tokens", "output_tokens")})
    costs = [r["cost_usd"] for r in out if r["cost_usd"] is not None]
    totals["cost_usd"] = round(sum(costs), 4) if costs else None
    return {"rows": out, "totals": totals}
