"""Platform settings for Super Admins: SMTP, embedding, search."""

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.api.deps import client_ip, require_roles
from app.core.db import get_db
from app.models import Role, User
from app.services import mail, search_settings
from app.services.logs import log_event

router = APIRouter(prefix="/platform", tags=["platform"])
super_admin = require_roles(Role.SUPER_ADMIN)


class SmtpIn(BaseModel):
    host: str | None = Field(default=None, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    security: str | None = None
    username: str | None = Field(default=None, max_length=255)
    # Write-only. Omit to keep the stored password, "" to clear it.
    password: str | None = None
    from_address: EmailStr | None = None


class EmbeddingIn(BaseModel):
    url: str | None = Field(default=None, max_length=500)
    model: str | None = Field(default=None, max_length=200)
    # Write-only. Omit to keep, "" to clear.
    api_key: str | None = None


class SearchIn(BaseModel):
    chat_passages: int
    reranker_candidates: int
    planner_mode: str | None = Field(default=None, pattern="^(automatic|always|off)$")  # None = unchanged


class SmtpTest(BaseModel):
    to: EmailStr


@router.get("/smtp")
def get_smtp(db: Session = Depends(get_db), _: User = Depends(super_admin)) -> dict:
    return mail.public_smtp(mail.get_smtp(db))


@router.put("/smtp")
def put_smtp(body: SmtpIn, request: Request, db: Session = Depends(get_db), admin: User = Depends(super_admin)) -> dict:
    if body.security is not None and body.security not in mail.SECURITY_MODES:
        raise HTTPException(422, f"Security must be one of: {', '.join(sorted(mail.SECURITY_MODES))}.")
    cfg = mail.save_smtp(db, body.model_dump(exclude_unset=True))
    changed = [k for k, v in body.model_dump().items() if v is not None]
    log_event(db, "platform.smtp_updated", actor=admin, ip=client_ip(request), detail={"fields": changed})
    return mail.public_smtp(cfg)


@router.post("/smtp/test")
def test_smtp(body: SmtpTest, request: Request, db: Session = Depends(get_db), admin: User = Depends(super_admin)) -> dict:
    cfg = mail.get_smtp(db)
    if not mail.is_configured(cfg):
        raise HTTPException(400, "SMTP is not configured.")
    try:
        mail.send_mail(cfg, body.to, "Mentis SMTP test", "SMTP is configured correctly.")
    except Exception as e:  # noqa: BLE001 - report the SMTP error to the admin
        log_event(db, "platform.smtp_test_failed", kind="system", level="error", actor=admin, ip=client_ip(request), detail={"error": str(e)[:300]})
        return {"ok": False, "error": str(e)[:300]}
    log_event(db, "platform.smtp_test_ok", actor=admin, ip=client_ip(request))
    return {"ok": True}


@router.get("/status")
def platform_status(db: Session = Depends(get_db), _: User = Depends(super_admin)) -> dict:
    """Health of each service, for the Service status page."""
    import time

    from sqlalchemy import text

    from app import __version__
    from app.services import jobs, storage

    def timed(fn):
        t0 = time.perf_counter()
        try:
            ok = bool(fn())
        except Exception:  # noqa: BLE001 - a failing check means the service is down
            ok = False
        return ok, round((time.perf_counter() - t0) * 1000)

    from app.services import embeddings, vector_index

    db_ok, db_ms = timed(lambda: db.execute(text("SELECT 1")) is not None)
    st_ok, st_ms = timed(lambda: storage.get_storage().ping())
    q = jobs.queue_health()
    vx_ok, vx_ms = timed(lambda: vector_index.client().get_collections() is not None)
    cfg = embeddings.get_config(db)
    em_ok, em_ms = timed(lambda: len(embeddings.embed(cfg, ["health check"])[0]) > 0)
    services = [
        {"name": "API backend", "category": "Core", "state": "ok", "latency_ms": None, "detail": f"v{__version__}"},
        {"name": "PostgreSQL", "category": "Data", "state": "ok" if db_ok else "down", "latency_ms": db_ms, "detail": ""},
        {"name": "MinIO (documents)", "category": "Data", "state": "ok" if st_ok else "down", "latency_ms": st_ms, "detail": ""},
        {"name": "Redis (job queue)", "category": "Data", "state": "ok" if q["redis"] else "down", "latency_ms": None,
         "detail": f"{q['queued']} jobs waiting" if q["redis"] else ""},
        {"name": "Ingestion worker", "category": "Core", "state": "ok" if q["workers"] else "down", "latency_ms": None,
         "detail": f"{q['workers']} running" if q["workers"] else "no worker listening"},
        {"name": "Qdrant (vector index)", "category": "AI", "state": "ok" if vx_ok else "down", "latency_ms": vx_ms, "detail": ""},
        {"name": "Embeddings", "category": "AI", "state": "ok" if em_ok else "down", "latency_ms": em_ms,
         "detail": cfg["model"] if em_ok else f"not reachable at {cfg['url']}"},
    ]
    from app.services import reranker

    rr_t0 = time.perf_counter()
    rr = reranker.info(search_settings.get(db)["reranker_candidates"])
    if rr.get("enabled"):
        # Optional: when it does not answer, answers keep the hybrid order (slower to be right, never down).
        failed, read = reranker.failures(db)
        detail = (f"{rr.get('model')} · {rr.get('candidates')} passages" if rr.get("reachable")
                  else "not reachable: answers use the hybrid search order")
        if failed:  # it answers its health check but refused or timed out on real questions (0.9.21)
            detail = f"failed on {failed} of {read} questions in the last hour: answers use the hybrid search order (see the api log)"
        services.append({"name": "Reranker", "category": "AI", "state": "ok" if rr.get("reachable") and not failed else "degraded",
                         "latency_ms": round((time.perf_counter() - rr_t0) * 1000) if rr.get("reachable") else None,
                         "detail": detail})
    services.extend(_llm_status(db))
    services.extend(_integration_status(db))
    from app.services import syslog

    sc = syslog.get_config(db)
    if sc["enabled"]:
        f = syslog.forwarder
        services.append({"name": "Syslog forwarding", "category": "Logs", "state": "degraded" if f.last_error else "ok",
                         "latency_ms": None, "detail": f.last_error or f"{sc['protocol'].upper()} {sc['host']}:{sc['port']} · {f.sent} sent, {f.dropped} dropped"})
    return {"services": services}


def _llm_status(db: Session) -> list[dict]:
    """One line per AI provider. The check lists models, so it costs no tokens."""
    import time

    from sqlalchemy import select

    from app.models import LlmProvider
    from app.services import llm

    providers = db.scalars(select(LlmProvider).order_by(LlmProvider.name)).all()
    if not providers:
        return [{"name": "AI provider", "category": "AI", "state": "down", "latency_ms": None,
                 "detail": "none configured: the chat cannot answer"}]
    out = []
    for p in providers:
        t0 = time.perf_counter()
        ok, detail = llm.ping(llm.provider_config(p))
        out.append({"name": f"LLM: {p.name}" + (" (default)" if p.is_default else ""), "category": "AI",
                    "state": "ok" if ok else "down", "latency_ms": round((time.perf_counter() - t0) * 1000), "detail": detail})
    return out


def _integration_status(db: Session, limit: int = 25) -> list[dict]:
    """One line per active integration of an enabled plugin: its Test with a short timeout, all in
    parallel, so a few unreachable systems do not hold the page for minutes."""
    import time
    from concurrent.futures import ThreadPoolExecutor

    from sqlalchemy import select

    from app.models import Integration, Tenant
    from app.services import integrations

    on = integrations.enabled_plugins(db)
    rows = db.execute(select(Integration, Tenant).join(Tenant, Tenant.id == Integration.tenant_id)
                      .where(Integration.enabled.is_(True), Tenant.status != "disabled")
                      .order_by(Tenant.name, Integration.name)).all()
    items = []
    for inst, tenant in rows:
        c = integrations.usable_connector(db, inst.plugin) if inst.plugin in on else None
        if c is not None:
            items.append((inst, c, f"{c.manifest.label}: {tenant.name} · {inst.name}"))
    if not items:
        return []
    private = integrations.allow_private(db)  # read once here: the threads below never touch the session
    for inst, _, _ in items[:limit]:
        _ = inst.config, inst.secrets_enc, inst.id, inst.plugin, inst.updated_at  # loaded before the threads start

    def check(item):
        inst, c, _ = item
        t0 = time.perf_counter()
        ok, detail = integrations.test_loaded(inst, c, private, timeout=5)
        return ok, detail, round((time.perf_counter() - t0) * 1000)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(check, items[:limit]))
    out = [{"name": name, "category": "Integrations", "state": "ok" if ok else "down", "latency_ms": ms, "detail": detail}
           for (_, _, name), (ok, detail, ms) in zip(items[:limit], results, strict=True)]
    if len(items) > limit:
        out.append({"name": "More integrations", "category": "Integrations", "state": "ok", "latency_ms": None,
                    "detail": f"only the first {limit} are checked here"})
    return out


# --- Search: passages per answer and reranker candidates (0.9.9) ----------------

@router.get("/search")
def get_search(db: Session = Depends(get_db), _: User = Depends(super_admin)) -> dict:
    from app.models.tenant import CHAT_PASSAGES_RANGE

    return {**search_settings.get(db), "chat_passages_range": list(CHAT_PASSAGES_RANGE),
            "reranker_range": list(search_settings.RERANKER_RANGE), "planner_modes": list(search_settings.PLANNER_MODES)}


@router.put("/search")
def put_search(body: SearchIn, request: Request, db: Session = Depends(get_db), admin: User = Depends(super_admin)) -> dict:
    before = search_settings.get(db)
    try:
        out = search_settings.save(db, body.chat_passages, body.reranker_candidates, body.planner_mode)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    log_event(db, "platform.search_updated", actor=admin, ip=client_ip(request), detail={"before": before, "after": out})
    return out


# --- Embedding and Qdrant ------------------------------------------------------

@router.get("/embedding")
def get_embedding(db: Session = Depends(get_db), _: User = Depends(super_admin)) -> dict:
    from app.models import PlatformSetting
    from app.services import embeddings, vector_index
    from app.worker.tasks import REINDEX_STATE

    out = embeddings.public_config(embeddings.get_config(db))
    row = db.get(PlatformSetting, REINDEX_STATE)
    from app.services.indexing import job_active
    from app.worker.tasks import REPROCESS_STATE

    again = db.get(PlatformSetting, REPROCESS_STATE)
    # "active": queued or running and recent; a job left "running" by a stopped worker is not.
    out["reindex"] = {**row.value, "active": job_active("reindex", row.value)} if row and row.value else None
    from app.services import reranker
    out["reranker"] = reranker.info(search_settings.get(db)["reranker_candidates"])
    out["reprocess"] = {**again.value, "active": job_active("reprocess", again.value)} if again and again.value else None
    try:
        out["index"] = vector_index.stats()
    except Exception:  # noqa: BLE001 - shown as unavailable
        out["index"] = None
    return out


@router.put("/embedding")
def put_embedding(body: EmbeddingIn, request: Request, db: Session = Depends(get_db), admin: User = Depends(super_admin)) -> dict:
    from app.services import embeddings

    if body.url is not None and not body.url.startswith(("http://", "https://")):
        raise HTTPException(422, "The URL must start with http:// or https://.")
    from app.services.llm_config import same_origin

    before = embeddings.get_config(db)["url"]
    try:
        cfg = embeddings.save_config(db, body.url, body.model, body.api_key)
    except embeddings.EmbeddingSettingRefused as e:
        raise HTTPException(422, str(e)) from None
    # Every document and question goes to this address: a move is a warning in the logs.
    log_event(db, "platform.embedding_updated", actor=admin, ip=client_ip(request),
              level="info" if same_origin(before, cfg["url"]) else "warning",
              detail={"url": cfg["url"], "model": cfg["model"], "api_key_changed": body.api_key is not None})
    return embeddings.public_config(cfg)


@router.post("/embedding/test")
def test_embedding(db: Session = Depends(get_db), _: User = Depends(super_admin)) -> dict:
    from app.services import embeddings

    cfg = embeddings.get_config(db)
    try:
        vec = embeddings.embed(cfg, ["Mentis embedding test"])[0]
    except embeddings.EmbeddingError as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "dimensions": len(vec), "model": cfg["model"]}


@router.post("/embedding/reindex", status_code=202)
def reindex(request: Request, missing: bool = False, db: Session = Depends(get_db),
            admin: User = Depends(super_admin)) -> dict:
    """`missing=true`: index again only the versions the last reindex listed as missing."""
    from app.models import PlatformSetting
    from app.models.base import utcnow
    from app.services import jobs
    from app.services.indexing import job_active
    from app.worker.tasks import REINDEX_STATE, REPROCESS_STATE

    row = db.get(PlatformSetting, REINDEX_STATE)
    if row and job_active("reindex", row.value):
        raise HTTPException(409, "A reindex is already running.")
    again = db.get(PlatformSetting, REPROCESS_STATE)
    if again and job_active("reprocess", again.value):
        raise HTTPException(409, "Documents are being reprocessed: reindex when it finishes.")
    # An index cleared by a failed or interrupted run stays "blocking" until a run succeeds.
    blocking = bool(row and (row.value or {}).get("blocking"))
    queued = {"status": "queued", "requested_at": utcnow().isoformat(), "blocking": blocking}
    if missing:
        listed = (row.value or {}).get("missing") if row else None
        if not listed:
            raise HTTPException(409, "No document is missing from the index.")
        queued["missing"] = listed  # kept for the run, which indexes just these
    if row is None:
        db.add(PlatformSetting(key=REINDEX_STATE, value=queued))
    else:
        row.value = queued
    db.commit()
    try:
        jobs.enqueue_reindex(missing_only=missing)
    except Exception:  # noqa: BLE001 - Redis down: do not leave the state "queued" forever (it blocks every later reindex)
        row = db.get(PlatformSetting, REINDEX_STATE)
        row.value = {"status": "failed", "error": "The job queue (Redis) is not reachable. Try again later.", "blocking": blocking,
                     "missing": queued.get("missing")}
        db.commit()
        raise HTTPException(503, "The job queue (Redis) is not reachable. Try again later.") from None
    log_event(db, "index.reindex_requested", actor=admin, ip=client_ip(request), detail={"missing_only": missing})
    return {"status": "queued"}


@router.post("/embedding/reprocess", status_code=202)
def reprocess(request: Request, db: Session = Depends(get_db), admin: User = Depends(super_admin)) -> dict:
    """Read every document again from its original file with the current readers (after an upgrade
    that improves them). Documents stay in answers meanwhile; approval does not change."""
    from app.models import PlatformSetting
    from app.models.base import utcnow
    from app.services import embeddings, indexing, jobs
    from app.services.indexing import job_active
    from app.worker.tasks import REINDEX_STATE, REPROCESS_STATE

    busy = [db.get(PlatformSetting, k) for k in (REINDEX_STATE, REPROCESS_STATE)]
    if any(r and job_active(k, r.value) for r, k in zip(busy, ("reindex", "reprocess"), strict=True)):
        raise HTTPException(409, "A reindex or a reprocessing is already running.")
    try:
        indexing.check_ready(db, embeddings.get_config(db))
    except embeddings.EmbeddingError as e:
        raise HTTPException(409, str(e)) from None
    row = busy[1]
    queued = {"status": "queued", "requested_at": utcnow().isoformat()}
    if row is None:
        db.add(PlatformSetting(key=REPROCESS_STATE, value=queued))
    else:
        row.value = queued
    db.commit()
    try:
        jobs.enqueue_reprocess()
    except Exception:  # noqa: BLE001 - Redis down: do not leave the state "queued" forever
        row = db.get(PlatformSetting, REPROCESS_STATE)
        row.value = {"status": "failed", "error": "The job queue (Redis) is not reachable. Try again later."}
        db.commit()
        raise HTTPException(503, "The job queue (Redis) is not reachable. Try again later.") from None
    log_event(db, "documents.reprocess_requested", actor=admin, ip=client_ip(request))
    return {"status": "queued"}
