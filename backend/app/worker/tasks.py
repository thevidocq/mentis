"""Ingestion job: parse a stored version, save pages, images and chunks, then apply activation rules."""

import logging
import os
import time
import uuid

from sqlalchemy import delete, select

from app.core.config import get_settings
from app.core.db import get_db
from app.ingestion import ParseLimits
from app.ingestion.chunking import chunk_pages
from app.ingestion.isolated import parse_isolated
from app.models import Chunk, DocumentVersion, Tenant, VersionPage, VersionStatus
from app.models.base import utcnow
from app.services import embeddings, indexing, jobs, lexical, storage, vector_index, versions
from app.services.logs import log_event
from app.services.public_errors import public_message

_log = logging.getLogger("mentis.worker")


class StorageUnavailable(RuntimeError):
    """MinIO failed while processing; the message is safe to show to Tenant Admins."""


def ingest_version(version_id: str) -> None:
    db = next(get_db())
    version = db.get(DocumentVersion, uuid.UUID(version_id))
    if version is None:
        _log.warning("version %s no longer exists", version_id)
        return
    if version.status != VersionStatus.QUEUED:
        # A duplicate job (e.g. queued again by recovery just as the first one finished): processing
        # a ready version again would reset its approval and take it out of answers meanwhile.
        _log.warning("version %s is %s, not queued: job skipped", version_id, version.status)
        db.close()
        return
    version.status, version.error, version.status_at = VersionStatus.PROCESSING, None, utcnow()
    db.commit()
    prefix = storage.version_prefix(version.tenant_id, version.id)
    tenant_id = version.tenant_id

    store = storage.get_storage()
    try:
        try:
            data = store.get(version.storage_key)
        except Exception as e:  # noqa: BLE001 - the raw error carries the storage address and key
            raise StorageUnavailable("The stored file could not be read (document storage not reachable). Use Retry.") from e
        s = get_settings()
        result = parse_isolated(data, version.file_type, _limits(db, version.tenant_id),
                                parser=os.getenv("MENTIS_PARSER", "standard"))
        if _stopped(db, version_id):
            raise embeddings.ProcessingStopped()
        if not result.pages:
            raise ValueError("No content could be read from this file.")

        # Re-processing replaces previous output.
        db.execute(delete(Chunk).where(Chunk.version_id == version.id))
        db.execute(delete(VersionPage).where(VersionPage.version_id == version.id))
        for page in result.pages:
            image_key = None
            if page.image:
                image_key = storage.page_image_key(version.tenant_id, version.id, page.index)
                try:
                    store.put(image_key, page.image, "image/webp")
                except Exception as e:  # noqa: BLE001 - as above
                    raise StorageUnavailable("Page images could not be saved (document storage not reachable). Use Retry.") from e
            db.add(VersionPage(
                version_id=version.id, tenant_id=version.tenant_id, index=page.index, kind=page.kind,
                label=page.label, text=page.text, method=page.method, ocr_confidence=page.ocr_confidence,
                tables=page.tables, image_key=image_key, flags=page.flags,
            ))
        for i, c in enumerate(result.chunks if result.chunks is not None else chunk_pages(result.pages)):
            db.add(Chunk(version_id=version.id, tenant_id=version.tenant_id, ordinal=i, page_index=c.page_index,
                         heading=c.heading, text=c.text, chars=len(c.text)))

        stats = result.stats()
        if stats["chars"] == 0:
            raise ValueError("The file contains no readable text.")
        # Committed before the (long) embedding: no transaction holds the version row meanwhile, so
        # Stop and Delete answer at once instead of waiting for the worker (and stalling the app).
        db.commit()

        # Index as the last step: a version that cannot be indexed fails and never replaces the active one.
        cfg = embeddings.get_config(db)
        indexing.check_model(cfg)
        stats["chunks"] = indexing.index_version(db, version, cfg, active=False, stop=lambda: _stopped(db, version_id))
        # Stopped or deleted at the last moment: never turned ready (the row is locked until the commit).
        current = db.scalar(select(DocumentVersion.status).where(DocumentVersion.id == version.id).with_for_update())
        if current != VersionStatus.PROCESSING:
            raise embeddings.ProcessingStopped()

        version.stats = stats
        version.status = VersionStatus.READY
        version.processed_at = utcnow()
        versions.on_ready(db, version)  # flips the index flag too if the version becomes active
        db.commit()
        done = {"version": version.version, "pages": stats["pages"], "ocr_pages": stats["ocr_pages"], "approval": version.approval}
        done_target = version.original_filename
    except Exception as e:  # noqa: BLE001 - any failure marks the version failed; the active one is untouched
        db.rollback()
        version = db.get(DocumentVersion, uuid.UUID(version_id))
        if version is None:
            # Deleted while processing: drop page images and index points written meanwhile.
            storage.get_storage().delete_prefix(prefix)
            try:
                vector_index.delete_version(tenant_id, version_id)
            except Exception:  # noqa: BLE001 - search re-checks the database anyway
                _log.warning("could not clean index points for deleted version %s", version_id)
            db.close()
            return
        try:
            vector_index.delete_version(version.tenant_id, version.id)
        except Exception:  # noqa: BLE001 - index unreachable: search re-checks the database anyway
            _log.warning("could not clean index points for failed version %s", version_id)
        # Pages and passages are committed before indexing: a failed version keeps none.
        db.execute(delete(Chunk).where(Chunk.version_id == version.id))
        db.execute(delete(VersionPage).where(VersionPage.version_id == version.id))
        if isinstance(e, embeddings.ProcessingStopped) and version.status == VersionStatus.FAILED:
            # Stopped by an administrator: the version already says so (and the stop is logged).
            db.commit()
            db.close()
            _log.info("processing of version %s stopped", version_id)
            return
        version.status, version.is_active = VersionStatus.FAILED, False
        version.error = _user_message(e)
        version.processed_at = utcnow()
        db.commit()
        _log.exception("ingestion failed for version %s", version_id)
        try:
            log_event(db, "document.failed", kind="system", level="error", tenant_id=version.tenant_id,
                      target=version.original_filename,
                      detail={"version": version.version, "error": version.error, "cause": str(e.__cause__ or e)[:500]})
        finally:
            db.close()
        return
    # Logged after the commit and outside the try: a failure to write the log must never turn a
    # version already in use into a failed one (its index flags were already switched).
    try:
        log_event(db, "document.processed", kind="system", tenant_id=tenant_id, target=done_target, detail=done)
    except Exception:  # noqa: BLE001 - the version is processed; only the audit line is missing
        db.rollback()
        _log.exception("could not log the processing of version %s", version_id)
    finally:
        db.close()


def _stopped(db, version_id: str) -> bool:
    """True when the version was stopped (no longer processing) or deleted meanwhile. Ends the
    read-only transaction it opens, so the worker holds nothing while it embeds."""
    status = db.scalar(select(DocumentVersion.status).where(DocumentVersion.id == uuid.UUID(str(version_id))))
    db.commit()
    return status != VersionStatus.PROCESSING


def _user_message(e: Exception) -> str:
    # Shown to Tenant Admins: no service address or raw reply (the log event keeps the cause).
    if isinstance(e, embeddings.EmbeddingError | vector_index.VectorIndexError):
        return f"Indexing failed: {public_message(e)}"
    text = str(e) or e.__class__.__name__
    if "password" in text.lower() or "encrypt" in text.lower():
        return "The file is password-protected."
    if not isinstance(e, ValueError | TimeoutError | MemoryError | StorageUnavailable | StalePoints):
        # A library failing inside the file (struct, key or index errors...): its message means
        # nothing to the admin. The log event keeps the cause.
        return ("The file could not be read: it may be damaged, or use a feature Mentis cannot read. "
                "Save it again (for a PDF, print it to a new PDF) and upload it again.")
    return text[:500]


REINDEX_STATE = "reindex"
REPROCESS_STATE = "reprocess"


def _state(db, key: str, **value) -> None:
    from app.models import PlatformSetting

    value["updated_at"] = utcnow().isoformat()  # stale after the job timeout (indexing.job_active)
    row = db.get(PlatformSetting, key)
    if row is None:
        db.add(PlatformSetting(key=key, value=value))
    else:
        row.value = value
    db.commit()


def recover_interrupted() -> None:
    """At worker start: a reindex or reprocessing left "running" by a worker that stopped (a restart,
    an upgrade) never finishes on its own, and the admin page would wait for it for hours. A
    reprocessing continues where it stopped (its remaining work is saved); a reindex is reported as
    interrupted, so a Super Admin starts it again (answers stay paused if it had cleared the index)."""
    from app.models import PlatformSetting

    db = next(get_db())
    try:
        again = db.get(PlatformSetting, REPROCESS_STATE)
        work = db.get(PlatformSetting, REPROCESS_STATE + ".work")
        value = dict(again.value or {}) if again else {}
        if value.get("status") == "running" and not value.get("paused"):  # paused: its resume job is queued
            if work is not None:
                _log.warning("reprocess was interrupted at %s of %s: continuing", value.get("done"), value.get("total"))
                state = {k: v for k, v in value.items() if k != "updated_at"}
                _state(db, REPROCESS_STATE, **state)
                jobs.enqueue_reprocess(resume=True)
            else:
                _state(db, REPROCESS_STATE, **{**value, "status": "failed", "error": "Interrupted by a restart: start it again."})
        row = db.get(PlatformSetting, REINDEX_STATE)
        value = dict(row.value or {}) if row else {}
        if value.get("status") == "running":
            _log.warning("reindex was interrupted at %s of %s", value.get("done"), value.get("total"))
            _state(db, REINDEX_STATE, **{**value, "status": "failed",
                                         "error": "Interrupted by a restart: run Reindex everything again."})
    except Exception:  # noqa: BLE001 - never stop the worker from starting
        db.rollback()
        _log.exception("could not check for interrupted jobs")
    finally:
        db.close()


def reindex_all(missing_only: bool = False) -> None:
    """Rebuild every tenant's collection from stored chunks (after an embedding model change, or to
    add the BM25 vectors).

    While it runs, answers are paused with a clear message (indexing.check_ready): never an answer
    from a half-built index. A version that fails is tried once more (and an embedding batch that
    times out is split, services/embeddings); versions still failing are listed as `missing` on the
    Embedding page. Answers stay paused only if one of them is in use: a version waiting for
    approval or replaced answers nothing, so one of those failing does not stop the chat.
    `missing_only`: index just the versions the last run listed as missing, nothing is cleared.
    Versions that become ready meanwhile are indexed in a last pass."""
    from sqlalchemy import select

    from app.models import Document, PlatformSetting, Tenant

    db = next(get_db())
    state = lambda **v: _state(db, REINDEX_STATE, **v)  # noqa: E731
    before = db.get(PlatformSetting, REINDEX_STATE)
    previous = dict(before.value or {}) if before else {}
    cleared = bool(previous.get("blocking"))  # an earlier run left the index incomplete
    try:
        cfg = embeddings.get_config(db)
        # Probe the model first: it fails fast if the service is down (nothing is touched then).
        [probe] = embeddings.embed(cfg, ["Mentis"])
        cfg.update(indexed_model=cfg["model"], indexed_dim=len(probe))  # this run writes with the new model
        ready = db.scalars(select(DocumentVersion).where(DocumentVersion.status == VersionStatus.READY)).all()
        if missing_only:
            wanted = {m.get("id") for m in previous.get("missing") or []}
            ready = [v for v in ready if str(v.id) in wanted]
        done_ids = set()
        # Only clearing the index pauses answers; indexing the missing versions adds to a complete one.
        pause = cleared if missing_only else True
        state(status="running", done=0, total=len(ready), error=None, blocking=pause, missing=None)
        if not missing_only:
            # From the first deletion on the index may be incomplete: answers stay paused if this fails.
            cleared = True
            for tenant_id in {t for (t,) in db.execute(select(Tenant.id))}:
                vector_index.delete_tenant(tenant_id)
        failed: list = []

        def one(v) -> None:
            for attempt in (1, 2):
                try:
                    # Full batches: answers are paused during a reindex anyway, so no question waits.
                    indexing.index_version(db, v, cfg, active=v.is_active)
                    done_ids.add(v.id)
                    return
                except Exception:  # noqa: BLE001 - retried once, then reported by name
                    db.rollback()
                    if attempt == 2:
                        failed.append(v)
                        _log.exception("reindex: version %s failed", v.id)

        for i, v in enumerate(ready, start=1):
            one(v)
            # After every version: on a small host one can take a minute, and the page shows the progress.
            state(status="running", done=i, total=len(ready), error=None, blocking=pause)
        if not missing_only:
            # Versions that became ready while the index was cleared and rebuilt.
            for v in db.scalars(select(DocumentVersion).where(DocumentVersion.status == VersionStatus.READY)).all():
                if v.id not in done_ids and v.id not in {r.id for r in ready}:
                    one(v)
        missing = []
        for v in failed:
            doc = db.get(Document, v.document_id)
            missing.append({"id": str(v.id), "name": f"{doc.name if doc else v.original_filename} v{v.version}",
                            "in_use": bool(v.is_active)})
        in_use = [m for m in missing if m["in_use"]]
        embeddings.record_index(db, cfg["model"], len(probe))
        state(status="done", done=len(ready), total=len(ready), error=None, finished_at=utcnow().isoformat(),
              missing=missing or None, blocking=bool(in_use))
        if missing:
            log_event(db, "index.reindex_incomplete", kind="system", level="error" if in_use else "warning",
                      detail={"missing": [m["name"] for m in missing][:20], "in_use": len(in_use)})
        else:
            log_event(db, "index.reindexed", kind="system", detail={"versions": len(ready), "model": cfg["model"],
                                                                     "missing_only": missing_only})
    except Exception as e:  # noqa: BLE001 - report the failure on the admin page
        db.rollback()
        state(status="failed", error=str(e)[:500], blocking=cleared,
              missing=previous.get("missing") if missing_only else None)
        _log.exception("reindex failed")
        log_event(db, "index.reindex_failed", kind="system", level="error", detail={"error": str(e)[:300]})
    finally:
        db.close()


def reprocess_all(resume: bool = False) -> None:
    """Read every version in use or waiting again from its original file with the current readers,
    and swap its pages, chunks and index points in place: approval and activation do not change,
    and the version stays in answers throughout (new points are written before the old ones go).
    A version whose file can no longer be read keeps its current reading and is reported.
    Between documents it pauses while uploads wait: the rest continues as a new job behind them
    (resume=True), so a long reprocessing never delays new documents."""
    from sqlalchemy import select

    from app.models import Document, PlatformSetting

    db = next(get_db())
    state = lambda **v: _state(db, REPROCESS_STATE, **v)  # noqa: E731
    work_key = REPROCESS_STATE + ".work"  # remaining versions and findings, between the pauses

    def save(work: dict) -> None:
        row = db.get(PlatformSetting, work_key)
        if row is None:
            db.add(PlatformSetting(key=work_key, value=work))
        else:
            row.value = dict(work)
        db.commit()

    try:
        cfg = embeddings.get_config(db)
        indexing.check_model(cfg)
        if resume:
            row = db.get(PlatformSetting, work_key)
            if row is None:
                return
            work = dict(row.value)
        else:
            todo = [str(v.id) for v in db.scalars(select(DocumentVersion).where(DocumentVersion.status == VersionStatus.READY))]
            work = {"todo": todo, "total": len(todo), "failed": [], "stale": []}
            save(work)
        total = work["total"]
        state(status="running", done=total - len(work["todo"]), total=total, error=None)
        processed = 0
        while work["todo"]:
            if processed and jobs.uploads_waiting():
                save(work)
                state(status="running", done=total - len(work["todo"]), total=total, error=None, paused="uploads first")
                jobs.enqueue_reprocess(resume=True)
                return
            vid = uuid.UUID(work["todo"][0])
            try:
                _reprocess_version(db, vid, cfg)
            except StalePoints as e:  # the new reading is in use; its old points are reported apart
                work["stale"] = [*work["stale"], str(e)]
                _log.warning("reprocess: %s", e)
            except Exception:  # noqa: BLE001 - this version keeps its current reading
                db.rollback()
                v = db.get(DocumentVersion, vid)
                if v is not None:
                    doc = db.get(Document, v.document_id)
                    work["failed"] = [*work["failed"], f"{doc.name if doc else v.original_filename} v{v.version}"]
                _log.exception("reprocess: version %s failed", vid)
            work["todo"] = work["todo"][1:]
            processed += 1
            save(work)
            # After every version: reading one can take minutes (OCR), and the page shows the progress.
            state(status="running", done=total - len(work["todo"]), total=total, error=None)
        failed, stale = work["failed"], work["stale"]
        error = f"{len(failed)} version(s) kept their previous reading: {', '.join(failed[:10])}" if failed else None
        if stale:
            note = (f"{len(stale)} version(s) were read again but old index entries remain: {', '.join(stale[:10])}. "
                    "Run Reindex to remove them.")
            error = f"{error} {note}" if error else note
        state(status="done", done=total, total=total, error=error, finished_at=utcnow().isoformat())
        row = db.get(PlatformSetting, work_key)
        if row is not None:
            db.delete(row)
            db.commit()
        log_event(db, "documents.reprocessed", kind="system", level="warning" if failed or stale else "info",
                  detail={"versions": total, "failed": failed[:50], "stale_points": stale[:50]})
    except Exception as e:  # noqa: BLE001 - report the failure on the admin page
        db.rollback()
        state(status="failed", error=str(e)[:500])
        _log.exception("reprocess failed")
    finally:
        db.close()


def _limits(db, tenant_id) -> ParseLimits:
    tenant = db.get(Tenant, tenant_id)
    return ParseLimits(max_pages=get_settings().max_pages,
                       read_hidden_sheets=bool((tenant.settings or {}).get("read_hidden_sheets")) if tenant else False)


class StalePoints(RuntimeError):
    """A version read again whose old index points could not be removed (the new reading is in use)."""


def _reprocess_version(db, version_id, cfg: dict) -> None:
    from sqlalchemy import select

    version = db.get(DocumentVersion, version_id)
    if version is None or version.status != VersionStatus.READY:
        return
    store = storage.get_storage()
    s = get_settings()
    result = parse_isolated(store.get(version.storage_key), version.file_type, _limits(db, version.tenant_id),
                   parser=os.getenv("MENTIS_PARSER", "standard"))
    if not result.pages or result.stats()["chars"] == 0:
        raise ValueError("no readable text")
    new = [Chunk(id=uuid.uuid4(), version_id=version.id, tenant_id=version.tenant_id, ordinal=i, page_index=c.page_index,
                 heading=c.heading, text=c.text, chars=len(c.text))
           for i, c in enumerate(result.chunks if result.chunks is not None else chunk_pages(result.pages))]
    # Embedded before anything is written: no transaction holds the version while the model works,
    # so deleting the document meanwhile never waits for the worker.
    title = indexing.version_title(db, version)
    db.commit()
    texts = [indexing.chunk_text_for_embedding(c, title) for c in new]
    vectors = embeddings.embed(cfg, texts, retry=True, background=True)
    if db.scalar(select(DocumentVersion.status).where(DocumentVersion.id == version.id)) != VersionStatus.READY:
        return  # deleted (or failed) while being read
    old_chunks = [c for (c,) in db.execute(select(Chunk.id).where(Chunk.version_id == version.id))]
    db.execute(delete(VersionPage).where(VersionPage.version_id == version.id))
    for page in result.pages:
        image_key = None
        if page.image:
            image_key = storage.page_image_key(version.tenant_id, version.id, page.index)
            store.put(image_key, page.image, "image/webp")
        db.add(VersionPage(version_id=version.id, tenant_id=version.tenant_id, index=page.index, kind=page.kind,
                           label=page.label, text=page.text, method=page.method, ocr_confidence=page.ocr_confidence,
                           tables=page.tables, image_key=image_key, flags=page.flags))
    db.add_all(new)
    db.flush()
    vector_index.upsert_chunks(version.tenant_id, version.document_id, version.id, version.is_active,
                               [(c.id, v, lexical.document_vector(t)) for c, v, t in zip(new, vectors, texts, strict=True)])
    try:
        db.execute(delete(Chunk).where(Chunk.id.in_(old_chunks)))
        stats = result.stats()
        stats["chunks"] = len(new)
        version.stats = stats
        db.commit()
    except Exception:
        db.rollback()
        vector_index.delete_points(version.tenant_id, [c.id for c in new])
        raise
    # The new reading is committed. Old points carry the version id of a version in use, so they
    # would take places in searches: removed, retried, and reported apart if they stay.
    for attempt in (1, 2, 3):
        try:
            vector_index.delete_points(version.tenant_id, old_chunks)
            return
        except Exception:  # noqa: BLE001 - retried, then reported
            if attempt == 3:
                doc_name = version.original_filename
                raise StalePoints(f"{doc_name} v{version.version}") from None
            time.sleep(attempt)
