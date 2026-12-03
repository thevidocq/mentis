"""Documents of a tenant: upload, versions, preview, approval, restore, rename, delete.

Access: Tenant Admins, for the tenants they administer (General included when they have it).
Super Admins manage the platform and have no access to documents.
Every query filters by the tenant resolved here, never by IDs alone.
"""

import logging
import uuid
from datetime import datetime

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from app.api.deps import client_ip, require_roles
from app.core.config import get_settings
from app.core.db import get_db
from app.core.ratelimit import user_rate_limit
from app.models import (
    Document,
    DocumentDraft,
    DocumentVersion,
    Role,
    Tenant,
    User,
    VersionPage,
    VersionStatus,
)
from app.models.base import utcnow
from app.services import (
    access,
    doc_export,
    doc_overview,
    jobs,
    link_sources,
    retrieval,
    storage,
    versions,
    written_docs,
)
from app.services.embeddings import EmbeddingError
from app.services.logs import log_event
from app.services.public_errors import public_message
from app.services.uploads import (
    MIME,
    UploadError,
    check_upload,
    file_type_of,
    safe_filename,
)
from app.services.vector_index import VectorIndexError

_log = logging.getLogger("mentis.documents")
router = APIRouter(prefix="/tenants/{tenant_id}/documents", tags=["documents"])
admins = require_roles(Role.TENANT_ADMIN)

_MIME = MIME  # content types of the originals (services/uploads)


# --- Schemas -------------------------------------------------------------------

class VersionOut(BaseModel):
    id: uuid.UUID
    version: int
    original_filename: str
    file_type: str
    size_bytes: int
    status: str
    approval: str
    is_active: bool
    note: str | None
    error: str | None
    stats: dict
    uploaded_at: datetime
    processed_at: datetime | None


class LinkOut(BaseModel):
    """Documentation read from a link: where, how often, and the last check."""
    url: str
    check: str                       # 6h | 1d | 7d | manual
    checked_at: datetime | None
    next_check_at: datetime | None   # None: checked only on "Check now"
    status: str | None               # new_version | unchanged | error
    error: str | None


class DocumentOut(BaseModel):
    id: uuid.UUID
    name: str
    created_at: datetime
    active: VersionOut | None
    latest: VersionOut
    versions: int
    link: LinkOut | None = None
    category: str | None = None
    authored: bool = False           # written in Mentis: changes with Edit (0.9.0)


class DocumentDetail(BaseModel):
    id: uuid.UUID
    name: str
    versions: list[VersionOut]
    link: LinkOut | None = None
    category: str | None = None
    authored: bool = False
    draft_id: uuid.UUID | None = None  # a written document's next version being written


class WrittenIn(BaseModel):
    title: str = Field(min_length=1, max_length=400)
    category: str | None = Field(default=None, max_length=200)
    content: str = Field(max_length=written_docs.CONTENT_MAX + 10_000)
    note: str | None = Field(default=None, max_length=500)
    draft_id: uuid.UUID | None = None  # the draft this publishes, removed once published


class DraftIn(BaseModel):
    title: str = Field(default="", max_length=400)
    category: str | None = Field(default=None, max_length=200)
    content: str = Field(default="", max_length=written_docs.CONTENT_MAX + 10_000)
    form: str = Field(default="blank", max_length=20)
    document_id: uuid.UUID | None = None


class DraftOut(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID | None
    title: str
    category: str | None
    form: str
    updated_at: datetime
    content: str | None = None       # only when one draft is read


class WrittenContent(BaseModel):
    """What Edit opens: the draft if there is one, else the version Edit starts from."""
    title: str
    category: str | None
    content: str
    version: int | None
    next_version: int                # what Publish makes: the highest version + 1, also after a restore (0.9.1)
    draft_id: uuid.UUID | None


class CategoryIn(BaseModel):
    category: str | None = Field(default=None, max_length=200)


class LinkIn(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    name: str | None = Field(default=None, max_length=200)
    check: str = Field(default=link_sources.DEFAULT_CHECK, pattern="^(6h|1d|7d|manual)$")


class LinkCheckIn(BaseModel):
    check: str = Field(pattern="^(6h|1d|7d|manual)$")


class PageOut(BaseModel):
    index: int
    kind: str
    label: str
    text: str
    method: str
    ocr_confidence: float | None
    tables: int
    has_image: bool
    flags: list[str]


class SearchIn(BaseModel):
    question: str = Field(min_length=2, max_length=1000)


class PassageOut(BaseModel):
    score: float           # similarity by meaning (0 when found by its words only)
    keywords: bool = False  # found by its words too (BM25)
    rerank: float | None = None  # the reranker's score (0-1), when the reranker is on
    page_index: int
    page_label: str
    heading: str | None
    text: str


class Rename(BaseModel):
    name: str = Field(min_length=1, max_length=200)


# --- Access helpers --------------------------------------------------------------

def _tenant(db: Session, user: User, tenant_id: uuid.UUID) -> Tenant:
    tenant = db.get(Tenant, tenant_id)
    allowed = tenant is not None and (
        access.administers(db, user, tenant_id)
    )
    if not allowed:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tenant not found.")
    return tenant


def _document(db: Session, tenant: Tenant, document_id: uuid.UUID) -> Document:
    doc = db.scalar(select(Document).where(Document.id == document_id, Document.tenant_id == tenant.id))
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")
    return doc


def _version(db: Session, tenant: Tenant, version_id: uuid.UUID) -> DocumentVersion:
    v = db.scalar(select(DocumentVersion).where(DocumentVersion.id == version_id, DocumentVersion.tenant_id == tenant.id))
    if v is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Version not found.")
    return v


def _enqueue(v: DocumentVersion) -> None:
    """Queue processing. If Redis is down the version stays Queued: the worker's recovery queues it again."""
    try:
        jobs.enqueue_ingest(str(v.id))
    except Exception:  # noqa: BLE001 - the upload itself succeeded
        _log.warning("could not queue version %s; recovery will retry", v.id)


def _stored(key: str) -> bytes:
    try:
        return storage.get_storage().get(key)
    except Exception:  # noqa: BLE001 - MinIO down (or the object missing): no stack trace for the user
        _log.warning("could not read %s from storage", key, exc_info=True)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Document storage is not reachable. Try again later.") from None


def _attachment(name: str) -> str:
    """Content-Disposition for a download: an ASCII name plus the exact UTF-8 one."""
    from urllib.parse import quote

    ascii_name = name.encode("ascii", "replace").decode().replace('"', "").replace("?", "_")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name, safe='')}"


def _link(d: Document) -> LinkOut | None:
    if not d.source_url:
        return None
    every = link_sources.CHECKS.get(d.source_check or "")
    nxt = d.source_checked_at + every if every and d.source_checked_at else None
    return LinkOut(url=d.source_url, check=d.source_check or "manual", checked_at=d.source_checked_at, next_check_at=nxt,
                   status=d.source_status, error=d.source_error)


def _vout(v: DocumentVersion) -> VersionOut:
    return VersionOut.model_validate(v, from_attributes=True)


# --- Documents -------------------------------------------------------------------

@router.get("", response_model=list[DocumentOut])
def list_documents(tenant_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(admins)) -> list[DocumentOut]:
    tenant = _tenant(db, user, tenant_id)
    docs = db.scalars(select(Document).where(Document.tenant_id == tenant.id).order_by(Document.name)).all()
    out = []
    for d in docs:
        vs = db.scalars(select(DocumentVersion).where(DocumentVersion.document_id == d.id).order_by(DocumentVersion.version.desc())).all()
        if not vs:
            continue
        active = next((v for v in vs if v.is_active), None)
        out.append(DocumentOut(id=d.id, name=d.name, created_at=d.created_at, active=_vout(active) if active else None,
                               latest=_vout(vs[0]), versions=len(vs), link=_link(d),
                               category=d.category, authored=d.authored))
    return out


@router.post("", response_model=VersionOut, status_code=status.HTTP_201_CREATED)
async def upload(
    tenant_id: uuid.UUID,
    request: Request,
    file: UploadFile = File(...),
    note: str | None = Form(default=None, max_length=500),
    document_id: uuid.UUID | None = Form(default=None),  # "New version" of this document, whatever the file name
    db: Session = Depends(get_db),
    user: User = Depends(admins),
) -> VersionOut:
    tenant = _tenant(db, user, tenant_id)
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    try:
        checked = await run_in_threadpool(check_upload, file.filename or "", data)  # parsing checks are CPU-bound
    except UploadError as e:
        log_event(db, "document.upload_refused", level="warning", actor=user, tenant_id=tenant.id,
                  target=(file.filename or "")[:200], ip=client_ip(request), detail={"reason": str(e)})
        raise HTTPException(422, str(e)) from None

    name_key = checked.filename.lower()
    if document_id is not None:
        doc = db.scalar(select(Document).where(Document.id == document_id, Document.tenant_id == tenant.id))
        if doc is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")
        latest = db.scalar(select(DocumentVersion).where(DocumentVersion.document_id == doc.id)
                           .order_by(DocumentVersion.version.desc()).limit(1))
        if latest is not None and latest.file_type != checked.file_type:
            raise HTTPException(422, f"A new version must be a {latest.file_type.upper()} file, like the previous ones.")
    else:
        doc = db.scalar(select(Document).where(Document.tenant_id == tenant.id, Document.name_key == name_key))
    if doc is None:
        # A name a document had before it was renamed: uploading it again would create a second
        # document with the old content next to the renamed one, both used in answers.
        renamed = db.scalar(select(Document).join(DocumentVersion, DocumentVersion.document_id == Document.id)
                            .where(Document.tenant_id == tenant.id, func.lower(DocumentVersion.original_filename) == name_key)
                            .limit(1))
        if renamed is not None:
            db.rollback()
            raise HTTPException(status.HTTP_409_CONFLICT,
                                f"A document had this name and was renamed to {renamed.name}. To update it, upload this file "
                                f"as a new version of {renamed.name} (⋯ › Upload a new version); to keep both, rename the file first.")
    if doc is not None and doc.authored:  # its versions come from the editor
        raise HTTPException(422, f"{doc.name} is written in Mentis: open it and use Edit to change it, or upload the file with another name.")
    if doc is not None and doc.source_url:  # by id or by the same name: its versions come from its link
        raise HTTPException(422, "This document is read from a link: use Check now to read the page again.")
    # Same content already uploaded for this customer (any name, any version, any file type)?
    versions.lock_content(db, tenant.id, checked.sha256)
    duplicate = versions.duplicate_message(db, tenant.id, checked.sha256, doc)
    if duplicate:
        db.rollback()
        log_event(db, "document.upload_refused", level="warning", actor=user, tenant_id=tenant.id,
                  target=checked.filename[:200], ip=client_ip(request), detail={"reason": duplicate, "sha256": checked.sha256})
        raise HTTPException(status.HTTP_409_CONFLICT, duplicate)
    if doc is None:
        doc = Document(tenant_id=tenant.id, name=checked.filename, name_key=name_key, created_by=user.id)
        db.add(doc)
        try:
            db.flush()
        except IntegrityError:  # concurrent upload of the same new name
            db.rollback()
            raise HTTPException(status.HTTP_409_CONFLICT, "This document is being uploaded right now. Try again.") from None

    try:
        version = versions.store_version(db, tenant.id, doc, filename=checked.filename, file_type=checked.file_type, data=data,
                                         sha256=checked.sha256, content_type=_MIME[checked.file_type], user_id=user.id,
                                         note=(note or "").strip() or None)
    except versions.VersionConflict as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
    except versions.StorageDown as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e)) from None

    log_event(db, "document.uploaded", actor=user, tenant_id=tenant.id, target=checked.filename, ip=client_ip(request),
              detail={"version": version.version, "size": checked.size, "sha256": checked.sha256})
    _enqueue(version)
    db.refresh(version)
    out = _vout(version)
    if version.status != "ready" and (tenant.is_global or (tenant.settings or {}).get("require_approval")):
        # Not read yet, but it will wait for approval once read: say so now.
        out = out.model_copy(update={"approval": "pending"})
    return out


@router.post("/link", response_model=VersionOut, status_code=status.HTTP_201_CREATED)
async def add_link(tenant_id: uuid.UUID, body: LinkIn, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(admins)) -> VersionOut:
    """Documentation from a public link: read now, then checked for changes on its schedule."""
    tenant = _tenant(db, user, tenant_id)
    user_rate_limit(request, user.id, "lookup")
    try:
        doc, version = await run_in_threadpool(link_sources.add, db, tenant, body.url, body.name, body.check, user.id)
    except link_sources.LinkError as e:
        db.rollback()
        log_event(db, "document.link_refused", level="warning", actor=user, tenant_id=tenant.id, target=body.url[:200],
                  ip=client_ip(request), detail={"reason": str(e)})
        raise HTTPException(422, str(e)) from None
    except IntegrityError:  # the same name added at the same moment
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "A document with this name was just added: choose another name.") from None
    except versions.VersionConflict as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
    except versions.StorageDown as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e)) from None
    log_event(db, "document.link_added", actor=user, tenant_id=tenant.id, target=doc.name, ip=client_ip(request),
              detail={"url": doc.source_url, "check": doc.source_check, "version": version.version})
    db.refresh(version)
    return _vout(version)


@router.patch("/{document_id}/link", response_model=DocumentDetail)
def set_link_check(tenant_id: uuid.UUID, document_id: uuid.UUID, body: LinkCheckIn, request: Request,
                   db: Session = Depends(get_db), user: User = Depends(admins)) -> DocumentDetail:
    """How often the page is checked for changes."""
    tenant = _tenant(db, user, tenant_id)
    doc = _document(db, tenant, document_id)
    if not doc.source_url:
        raise HTTPException(422, "This document is not read from a link.")
    old, doc.source_check = doc.source_check, body.check
    db.commit()
    log_event(db, "document.link_updated", actor=user, tenant_id=tenant.id, target=doc.name, ip=client_ip(request),
              detail={"check": [old, body.check]})
    return get_document(tenant_id, document_id, db, user)


@router.post("/{document_id}/link/check", response_model=DocumentDetail)
async def check_link_now(tenant_id: uuid.UUID, document_id: uuid.UUID, request: Request,
                         db: Session = Depends(get_db), user: User = Depends(admins)) -> DocumentDetail:
    """Read the page now; a change becomes a new version."""
    tenant = _tenant(db, user, tenant_id)
    doc = _document(db, tenant, document_id)
    if not doc.source_url:
        raise HTTPException(422, "This document is not read from a link.")
    user_rate_limit(request, user.id, "lookup")
    result = await run_in_threadpool(link_sources.sync, db, doc, user.id)
    log_event(db, "document.link_checked", actor=user, tenant_id=tenant.id, target=doc.name, ip=client_ip(request),
              detail={"result": result, "error": doc.source_error})
    return get_document(tenant_id, document_id, db, user)


@router.get("/overview")
def overview(tenant_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(admins)) -> dict:
    """What answers can use today, what needs attention, recent changes (counts only, no content)."""
    return doc_overview.build(db, _tenant(db, user, tenant_id))


@router.get("/export")
def export_all(tenant_id: uuid.UUID, request: Request, format: str = Query(pattern="^(original|md|json)$"),
               db: Session = Depends(get_db), user: User = Depends(admins)) -> StreamingResponse:
    """Every document in use of the customer as a ZIP: originals, Markdown or JSON, plus manifest.json."""
    tenant = _tenant(db, user, tenant_id)
    user_rate_limit(request, user.id, "export")
    try:
        bundle = doc_export.zip_all(db, tenant, format, _stored, get_settings().export_max_mb * 1_000_000)
    except doc_export.ExportError as e:
        raise HTTPException(e.status, str(e)) from None
    log_event(db, "documents.exported", actor=user, tenant_id=tenant.id, target=tenant.name, ip=client_ip(request),
              detail={"format": format, "documents": bundle.count, "not_included": bundle.skipped})
    f = bundle.file
    return StreamingResponse(iter(lambda: f.read(256 * 1024), b""), media_type="application/zip",
                             headers={"Content-Disposition": _attachment(doc_export.zip_name(tenant, format)),
                                      "X-Content-Type-Options": "nosniff"},
                             background=BackgroundTask(f.close))


# --- Written in Mentis (0.9.0) ----------------------------------------------------

def _written_error(e: written_docs.WrittenError) -> HTTPException:
    return HTTPException(e.status, str(e))


def _draft(db: Session, tenant: Tenant, draft_id: uuid.UUID) -> DocumentDraft:
    d = db.scalar(select(DocumentDraft).where(DocumentDraft.id == draft_id, DocumentDraft.tenant_id == tenant.id))
    if d is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Draft not found.")
    return d


def _draft_out(d: DocumentDraft, content: bool = False) -> DraftOut:
    return DraftOut(id=d.id, document_id=d.document_id, title=d.title, category=d.category, form=d.form,
                    updated_at=d.updated_at, content=d.content if content else None)


@router.get("/categories", response_model=list[str])
def list_categories(tenant_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(admins)) -> list[str]:
    return written_docs.categories(db, _tenant(db, user, tenant_id).id)


@router.post("/written", response_model=VersionOut, status_code=status.HTTP_201_CREATED)
def write_document(tenant_id: uuid.UUID, body: WrittenIn, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(admins)) -> VersionOut:
    """Publish a new document written in Mentis: its first version, processed like an uploaded .md."""
    tenant = _tenant(db, user, tenant_id)
    draft = _draft(db, tenant, body.draft_id) if body.draft_id else None
    if draft is not None and draft.document_id is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This draft belongs to an existing document.")
    try:
        doc, version = written_docs.publish(db, tenant, user.id, title=body.title, category=body.category,
                                            content=body.content, note=body.note)
    except written_docs.WrittenError as e:
        db.rollback()
        raise _written_error(e) from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "A document with this title was just added: choose another title.") from None
    except versions.VersionConflict as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
    except versions.StorageDown as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e)) from None
    if draft is not None:
        db.delete(draft)
        db.commit()
    log_event(db, "document.written", actor=user, tenant_id=tenant.id, target=doc.name, ip=client_ip(request),
              detail={"version": version.version, "size": version.size_bytes, "category": doc.category})
    db.refresh(version)
    return _vout(version)


@router.get("/drafts", response_model=list[DraftOut])
def list_drafts(tenant_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(admins)) -> list[DraftOut]:
    return [_draft_out(d) for d in written_docs.drafts(db, _tenant(db, user, tenant_id).id)]


@router.post("/drafts", response_model=DraftOut, status_code=status.HTTP_201_CREATED)
def create_draft(tenant_id: uuid.UUID, body: DraftIn, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(admins)) -> DraftOut:
    """A new draft, or the draft of a written document's next version (its only one: updated if there)."""
    tenant = _tenant(db, user, tenant_id)
    doc = _document(db, tenant, body.document_id) if body.document_id else None
    try:
        d = written_docs.save_draft(db, tenant, user.id, draft=None, document=doc, title=body.title,
                                    category=body.category, content=body.content, form=body.form)
    except written_docs.WrittenError as e:
        db.rollback()
        raise _written_error(e) from None
    except IntegrityError:  # the same document's draft created at the same moment
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "This document's draft was just saved by someone else: open it again.") from None
    log_event(db, "document.draft_saved", actor=user, tenant_id=tenant.id, target=d.title, ip=client_ip(request),
              detail={"document": doc.name if doc else None})
    return _draft_out(d, content=True)


@router.get("/drafts/{draft_id}", response_model=DraftOut)
def get_draft(tenant_id: uuid.UUID, draft_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(admins)) -> DraftOut:
    return _draft_out(_draft(db, _tenant(db, user, tenant_id), draft_id), content=True)


@router.put("/drafts/{draft_id}", response_model=DraftOut)
def update_draft(tenant_id: uuid.UUID, draft_id: uuid.UUID, body: DraftIn, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(admins)) -> DraftOut:
    tenant = _tenant(db, user, tenant_id)
    d = _draft(db, tenant, draft_id)
    doc = _document(db, tenant, d.document_id) if d.document_id else None
    try:
        d = written_docs.save_draft(db, tenant, user.id, draft=d, document=doc, title=body.title,
                                    category=body.category, content=body.content, form=body.form)
    except written_docs.WrittenError as e:
        db.rollback()
        raise _written_error(e) from None
    log_event(db, "document.draft_saved", actor=user, tenant_id=tenant.id, target=d.title, ip=client_ip(request),
              detail={"document": doc.name if doc else None})
    return _draft_out(d, content=True)


@router.delete("/drafts/{draft_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_draft(tenant_id: uuid.UUID, draft_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(admins)) -> None:
    tenant = _tenant(db, user, tenant_id)
    d = _draft(db, tenant, draft_id)
    title = d.title
    db.delete(d)
    db.commit()
    log_event(db, "document.draft_deleted", actor=user, tenant_id=tenant.id, target=title, ip=client_ip(request))


@router.get("/{document_id}/written", response_model=WrittenContent)
def written_content(tenant_id: uuid.UUID, document_id: uuid.UUID, db: Session = Depends(get_db),
                    user: User = Depends(admins)) -> WrittenContent:
    """What Edit opens for a written document: its draft, else the version in use."""
    tenant = _tenant(db, user, tenant_id)
    doc = _document(db, tenant, document_id)
    if not doc.authored:
        raise HTTPException(422, "Only a document written in Mentis can be edited.")
    draft = db.scalar(select(DocumentDraft).where(DocumentDraft.document_id == doc.id))
    v = written_docs.source_version(db, doc)
    nxt = versions.next_version_number(db, doc)
    if draft is not None:
        return WrittenContent(title=draft.title, category=draft.category, content=draft.content,
                              version=v.version if v else None, next_version=nxt, draft_id=draft.id)
    title = written_docs.title_of(doc)
    if v is None:
        return WrittenContent(title=title, category=doc.category, content="", version=None, next_version=nxt, draft_id=None)
    text = _stored(v.storage_key).decode("utf-8", "replace")
    # The version's file starts with the title it had then (its file name), not necessarily today's.
    stored_title = v.original_filename[:-3] if v.original_filename.lower().endswith(".md") else v.original_filename
    return WrittenContent(title=title, category=doc.category, content=written_docs.from_markdown(stored_title, text),
                          version=v.version, next_version=nxt, draft_id=None)


@router.post("/{document_id}/written", response_model=VersionOut, status_code=status.HTTP_201_CREATED)
def edit_document(tenant_id: uuid.UUID, document_id: uuid.UUID, body: WrittenIn, request: Request,
                  db: Session = Depends(get_db), user: User = Depends(admins)) -> VersionOut:
    """Publish the next version of a written document (Edit). Earlier versions stay in Versions."""
    tenant = _tenant(db, user, tenant_id)
    doc = _document(db, tenant, document_id)
    old_name = doc.name
    try:
        doc, version = written_docs.publish(db, tenant, user.id, title=body.title, category=body.category,
                                            content=body.content, note=body.note, document=doc)
    except written_docs.WrittenError as e:
        db.rollback()
        raise _written_error(e) from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Another document already has this title.") from None
    except versions.VersionConflict as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
    except versions.StorageDown as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e)) from None
    db.execute(delete(DocumentDraft).where(DocumentDraft.document_id == doc.id))
    db.commit()
    log_event(db, "document.edited", actor=user, tenant_id=tenant.id, target=doc.name, ip=client_ip(request),
              detail={"version": version.version, "size": version.size_bytes,
                      **({"renamed_from": old_name} if old_name != doc.name else {})})
    db.refresh(version)
    return _vout(version)


@router.patch("/{document_id}/category", response_model=DocumentDetail)
def set_category(tenant_id: uuid.UUID, document_id: uuid.UUID, body: CategoryIn, request: Request,
                 db: Session = Depends(get_db), user: User = Depends(admins)) -> DocumentDetail:
    """The category of any document (uploaded, from a link or written)."""
    tenant = _tenant(db, user, tenant_id)
    doc = _document(db, tenant, document_id)
    try:
        category = written_docs.clean_category(body.category)
    except written_docs.WrittenError as e:
        raise _written_error(e) from None
    old, doc.category = doc.category, category
    db.commit()
    log_event(db, "document.category_changed", actor=user, tenant_id=tenant.id, target=doc.name, ip=client_ip(request),
              detail={"category": [old, category]})
    return get_document(tenant_id, document_id, db, user)


@router.get("/{document_id}", response_model=DocumentDetail)
def get_document(tenant_id: uuid.UUID, document_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(admins)) -> DocumentDetail:
    tenant = _tenant(db, user, tenant_id)
    doc = _document(db, tenant, document_id)
    vs = db.scalars(select(DocumentVersion).where(DocumentVersion.document_id == doc.id).order_by(DocumentVersion.version.desc())).all()
    draft = db.scalar(select(DocumentDraft.id).where(DocumentDraft.document_id == doc.id)) if doc.authored else None
    return DocumentDetail(id=doc.id, name=doc.name, versions=[_vout(v) for v in vs], link=_link(doc),
                          category=doc.category, authored=doc.authored, draft_id=draft)


@router.patch("/{document_id}", response_model=DocumentDetail)
def rename_document(tenant_id: uuid.UUID, document_id: uuid.UUID, body: Rename, request: Request,
                    db: Session = Depends(get_db), user: User = Depends(admins)) -> DocumentDetail:
    tenant = _tenant(db, user, tenant_id)
    doc = _document(db, tenant, document_id)
    try:
        name = safe_filename(body.name)
    except UploadError as e:
        raise HTTPException(422, str(e)) from None
    # Keep the file type: versions of one document must all be the same type (.yml and .yaml are one).
    if "." not in name or file_type_of(name) != file_type_of(doc.name):
        raise HTTPException(422, f"Keep the .{doc.name.rsplit('.', 1)[-1].lower()} extension.")
    old = doc.name
    doc.name, doc.name_key = name, name.lower()
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Another document already has this name.") from None
    log_event(db, "document.renamed", actor=user, tenant_id=tenant.id, target=name, ip=client_ip(request), detail={"from": old})
    return get_document(tenant_id, document_id, db, user)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(tenant_id: uuid.UUID, document_id: uuid.UUID, request: Request,
                    db: Session = Depends(get_db), user: User = Depends(admins)) -> None:
    tenant = _tenant(db, user, tenant_id)
    doc = _document(db, tenant, document_id)
    name = doc.name
    versions.delete_document(db, doc)
    log_event(db, "document.deleted", level="warning", actor=user, tenant_id=tenant.id, target=name, ip=client_ip(request))


# --- Versions ----------------------------------------------------------------------

@router.get("/versions/{version_id}", response_model=VersionOut)
def get_version(tenant_id: uuid.UUID, version_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(admins)) -> VersionOut:
    return _vout(_version(db, _tenant(db, user, tenant_id), version_id))


@router.get("/versions/{version_id}/pages", response_model=list[PageOut])
def version_pages(tenant_id: uuid.UUID, version_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(admins)) -> list[PageOut]:
    tenant = _tenant(db, user, tenant_id)
    v = _version(db, tenant, version_id)
    pages = db.scalars(select(VersionPage).where(VersionPage.version_id == v.id, VersionPage.tenant_id == tenant.id).order_by(VersionPage.index)).all()
    return [PageOut(index=p.index, kind=p.kind, label=p.label, text=p.text, method=p.method, ocr_confidence=p.ocr_confidence,
                    tables=p.tables, has_image=bool(p.image_key), flags=p.flags or []) for p in pages]


@router.get("/versions/{version_id}/pages/{index}/image")
def page_image(tenant_id: uuid.UUID, version_id: uuid.UUID, index: int, db: Session = Depends(get_db), user: User = Depends(admins)) -> Response:
    tenant = _tenant(db, user, tenant_id)
    v = _version(db, tenant, version_id)
    page = db.scalar(select(VersionPage).where(VersionPage.version_id == v.id, VersionPage.index == index))
    if page is None or not page.image_key:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No image for this page.")
    return Response(_stored(page.image_key), media_type=storage.image_type(page.image_key),
                    headers={"X-Content-Type-Options": "nosniff"})


@router.get("/versions/{version_id}/original")
def download_original(tenant_id: uuid.UUID, version_id: uuid.UUID, request: Request, db: Session = Depends(get_db), user: User = Depends(admins)) -> Response:
    tenant = _tenant(db, user, tenant_id)
    v = _version(db, tenant, version_id)
    data = _stored(v.storage_key)
    log_event(db, "document.downloaded", actor=user, tenant_id=tenant.id, target=v.original_filename, ip=client_ip(request),
              detail={"version": v.version})
    return Response(data, media_type="application/octet-stream", headers={
        "Content-Disposition": _attachment(v.original_filename),
        "X-Content-Type-Options": "nosniff",
    })


@router.get("/versions/{version_id}/export")
def export_version(tenant_id: uuid.UUID, version_id: uuid.UUID, request: Request, format: str = Query(pattern="^(md|json)$"),
                   db: Session = Depends(get_db), user: User = Depends(admins)) -> Response:
    """One version as Markdown or JSON (the text Mentis read; JSON also has the indexed passages)."""
    import json

    tenant = _tenant(db, user, tenant_id)
    v = _version(db, tenant, version_id)
    user_rate_limit(request, user.id, "export")
    try:
        doc_export.readable(v)
    except doc_export.ExportError as e:
        raise HTTPException(e.status, str(e)) from None
    doc = db.get(Document, v.document_id)
    name = f"{doc_export.stem(doc.name)} v{v.version}.{format}"
    if format == "md":
        body, media = doc_export.markdown(db, tenant, doc, v).encode(), "text/markdown; charset=utf-8"
    else:
        body = json.dumps(doc_export.as_json(db, tenant, doc, v), ensure_ascii=False, indent=1).encode()
        media = "application/json"
    log_event(db, "document.exported", actor=user, tenant_id=tenant.id, target=doc.name, ip=client_ip(request),
              detail={"version": v.version, "format": format})
    return Response(body, media_type=media, headers={"Content-Disposition": _attachment(name), "X-Content-Type-Options": "nosniff"})


def _transition(action: str, tenant_id: uuid.UUID, version_id: uuid.UUID, request: Request, db: Session, user: User) -> VersionOut:
    tenant = _tenant(db, user, tenant_id)
    v = _version(db, tenant, version_id)
    try:
        if action == "approve":
            versions.approve(db, v, user.id)
        elif action == "reject":
            versions.reject(db, v, user.id)
        elif action == "restore":
            versions.restore(db, v)
    except versions.VersionError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
    except VectorIndexError as e:  # Qdrant unreachable: nothing is committed, the active version stays
        db.rollback()
        _log.warning("could not %s version %s: %s", action, v.id, e)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, public_message(e)) from None
    db.commit()
    self_approved = action == "approve" and versions.author(db, v) == user.id
    doc = db.get(Document, v.document_id)
    # The document as the admin sees it now (it may have been renamed), the version's file in the detail.
    log_event(db, f"document.version_{action}d" if action != "reject" else "document.version_rejected", actor=user,
              tenant_id=tenant.id, target=doc.name if doc else v.original_filename, ip=client_ip(request),
              level="warning" if self_approved else "info",
              detail={"version": v.version, "file": v.original_filename, **({"self_approved": True} if self_approved else {})})
    return _vout(v)


class BulkIn(BaseModel):
    action: str = Field(pattern="^(approve|reject|retry|delete)$")
    version_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


class BulkFailure(BaseModel):
    version_id: uuid.UUID
    document: str | None = None
    version: int | None = None
    error: str


class BulkOut(BaseModel):
    done: list[uuid.UUID]
    failed: list[BulkFailure]


@router.post("/versions/bulk", response_model=BulkOut)
def bulk_versions(tenant_id: uuid.UUID, body: BulkIn, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(admins)) -> BulkOut:
    """Approve or reject several waiting versions, or retry or delete several failed ones, at once.
    Each one goes through the same path as one at a time (permissions, Approval by another person, a
    newer version in use, duplicates), is committed and logged on its own; one that cannot be done is
    reported with its reason, the others go on."""
    _tenant(db, user, tenant_id)
    done, failed = [], []
    for vid in dict.fromkeys(body.version_ids):
        try:
            if body.action == "retry":
                _retry(tenant_id, vid, request, db, user)
            elif body.action == "delete":
                _delete_failed(tenant_id, vid, request, db, user)
            else:
                _transition(body.action, tenant_id, vid, request, db, user)
            done.append(vid)
        except HTTPException as e:
            db.rollback()
            v = db.get(DocumentVersion, vid)
            doc = db.get(Document, v.document_id) if v is not None and v.tenant_id == tenant_id else None
            failed.append(BulkFailure(version_id=vid, document=doc.name if doc else None,
                                      version=v.version if doc else None, error=str(e.detail)))
    return BulkOut(done=done, failed=failed)


@router.post("/versions/{version_id}/approve", response_model=VersionOut)
def approve_version(tenant_id: uuid.UUID, version_id: uuid.UUID, request: Request, db: Session = Depends(get_db), user: User = Depends(admins)) -> VersionOut:
    return _transition("approve", tenant_id, version_id, request, db, user)


@router.post("/versions/{version_id}/reject", response_model=VersionOut)
def reject_version(tenant_id: uuid.UUID, version_id: uuid.UUID, request: Request, db: Session = Depends(get_db), user: User = Depends(admins)) -> VersionOut:
    return _transition("reject", tenant_id, version_id, request, db, user)


@router.post("/versions/{version_id}/restore", response_model=VersionOut)
def restore_version(tenant_id: uuid.UUID, version_id: uuid.UUID, request: Request, db: Session = Depends(get_db), user: User = Depends(admins)) -> VersionOut:
    return _transition("restore", tenant_id, version_id, request, db, user)


@router.post("/versions/{version_id}/stop", response_model=VersionOut)
def stop_version(tenant_id: uuid.UUID, version_id: uuid.UUID, request: Request, db: Session = Depends(get_db), user: User = Depends(admins)) -> VersionOut:
    """Stop a version waiting or being processed. It ends as failed ("Stopped"), with Retry and Delete;
    the worker drops what it wrote at its next check. The version in use is untouched."""
    tenant = _tenant(db, user, tenant_id)
    v = _version(db, tenant, version_id)
    if v.status not in (VersionStatus.QUEUED, VersionStatus.PROCESSING):
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a version waiting or being processed can be stopped.")
    v.status, v.is_active = VersionStatus.FAILED, False
    v.error = f"Stopped by {user.full_name}. Use Retry to process it again."
    v.processed_at = utcnow()
    db.commit()
    log_event(db, "document.stopped", actor=user, tenant_id=tenant.id, target=v.original_filename, ip=client_ip(request),
              detail={"version": v.version})
    db.refresh(v)
    return _vout(v)


@router.post("/versions/{version_id}/retry", response_model=VersionOut)
def retry_version(tenant_id: uuid.UUID, version_id: uuid.UUID, request: Request, db: Session = Depends(get_db), user: User = Depends(admins)) -> VersionOut:
    return _retry(tenant_id, version_id, request, db, user)


def _delete_failed(tenant_id: uuid.UUID, version_id: uuid.UUID, request: Request, db: Session, user: User) -> None:
    """A failed version goes; so does its document when it has no other version (bulk "Delete")."""
    tenant = _tenant(db, user, tenant_id)
    v = _version(db, tenant, version_id)
    if v.status != VersionStatus.FAILED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a failed version can be deleted here.")
    doc = db.get(Document, v.document_id)
    others = db.scalar(select(func.count()).select_from(DocumentVersion).where(
        DocumentVersion.document_id == doc.id, DocumentVersion.id != v.id))
    if others:
        name, number = v.original_filename, v.version
        versions.delete_versions(db, [v])
        log_event(db, "document.version_deleted", level="warning", actor=user, tenant_id=tenant.id, target=name,
                  ip=client_ip(request), detail={"version": number})
    else:
        name = doc.name
        versions.delete_document(db, doc)
        log_event(db, "document.deleted", level="warning", actor=user, tenant_id=tenant.id, target=name, ip=client_ip(request))


def _retry(tenant_id: uuid.UUID, version_id: uuid.UUID, request: Request, db: Session, user: User) -> VersionOut:
    tenant = _tenant(db, user, tenant_id)
    v = _version(db, tenant, version_id)
    if v.status != VersionStatus.FAILED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a failed version can be processed again.")
    # Its content may have been uploaded again meanwhile (failed versions do not count as duplicates).
    doc = db.get(Document, v.document_id)
    duplicate = versions.duplicate_message(db, tenant.id, v.sha256, doc, exclude_version_id=v.id)
    if duplicate:
        raise HTTPException(status.HTTP_409_CONFLICT, duplicate.replace("This file", "This version"))
    v.status, v.error, v.status_at = VersionStatus.QUEUED, None, utcnow()
    db.commit()
    log_event(db, "document.retry", actor=user, tenant_id=tenant.id, target=v.original_filename, ip=client_ip(request), detail={"version": v.version})
    _enqueue(v)
    db.refresh(v)
    return _vout(v)


@router.post("/versions/{version_id}/search", response_model=list[PassageOut])
def test_question(tenant_id: uuid.UUID, version_id: uuid.UUID, body: SearchIn, request: Request,
                  db: Session = Depends(get_db), user: User = Depends(admins)) -> list[PassageOut]:
    """Preview's "test a question": the passages of this version that best match the question."""
    tenant = _tenant(db, user, tenant_id)
    v = _version(db, tenant, version_id)
    if v.status != VersionStatus.READY:
        raise HTTPException(status.HTTP_409_CONFLICT, "This version is not processed yet.")
    doc = db.get(Document, v.document_id)
    target = doc.name if doc else v.original_filename  # the document as the admin knows it now
    try:
        found = retrieval.search_version(db, v, body.question)
    except (EmbeddingError, VectorIndexError) as e:
        log_event(db, "document.test_question_failed", kind="system", level="error", actor=user, tenant_id=tenant.id,
                  target=target, detail={"error": str(e)[:300]})
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, public_message(e)) from None
    log_event(db, "document.test_question", actor=user, tenant_id=tenant.id, target=target,
              ip=client_ip(request), detail={"version": v.version})  # the question itself is not logged
    return [PassageOut(score=p.score, keywords=p.keywords, rerank=p.rerank, page_index=p.page_index, page_label=p.page_label, heading=p.heading,
                       text=p.text) for p in found]
