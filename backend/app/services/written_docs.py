"""Documents written in Mentis (0.9.0).

The editor in the browser writes Markdown; publishing turns it into a version exactly like an uploaded
.md file (the same checks, duplicate rule, storage, ingestion, approval, versions and restore). The
document is marked `authored`: it changes only with Edit, never by upload or link. A draft is kept
apart (`DocumentDraft`) and is never used in answers.

The version's file starts with the title as a level-1 heading, so passages carry it; the editor gets
the content back without it.
"""

import hashlib
import html
import re
import unicodedata

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Document, DocumentDraft, DocumentVersion, Tenant
from app.models.base import utcnow
from app.services import jobs, versions
from app.services.uploads import MIME, UploadError, check_upload, safe_filename

TITLE_MAX = 150
CATEGORY_MAX = 80
CONTENT_MAX = 500_000          # characters of Markdown (far below the upload limit)
FORMS = ("blank", "procedure", "faq", "checklist", "contacts", "table")
MAX_DRAFTS = 200               # per customer: drafts are stored text, not an unbounded store (0.9.3)


class WrittenError(ValueError):
    """A request that cannot be done, with the reason for the user and its HTTP status."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _plain(text: str) -> str:
    """One line: NFC, no control or format characters (bidi overrides), spaces collapsed."""
    text = unicodedata.normalize("NFC", text or "")
    text = "".join(" " if c in "\t\r\n" else c for c in text if unicodedata.category(c) not in ("Cc", "Cf") or c in "\t\r\n")
    return " ".join(text.split())


def clean_title(raw: str) -> str:
    title = _plain(raw).replace("/", "-").replace("\\", "-").strip(" .")
    if title.lower().endswith(".md"):
        title = title[:-3].rstrip(" .")
    if not title:
        raise WrittenError("Give the document a title.")
    if len(title) > TITLE_MAX:
        raise WrittenError(f"The title is longer than {TITLE_MAX} characters.")
    return title


def clean_category(raw: str | None) -> str | None:
    category = _plain(raw or "")
    if len(category) > CATEGORY_MAX:
        raise WrittenError(f"The category is longer than {CATEGORY_MAX} characters.")
    return category or None


# Link destinations a written document may hold (an allowlist, as OWASP recommends): web pages and
# e-mail. Anything else with a scheme (javascript:, data:, vbscript:, file:...) keeps its text and
# loses the link, so a downloaded file opened elsewhere cannot run it (0.9.3). Relative links and
# anchors have no scheme and stay.
SAFE_SCHEMES = ("http", "https", "mailto")
_SCHEME = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.\-]*):")
# Label: text with one level of nested brackets; destination: <...> or text with one level of
# balanced parentheses (CommonMark), then an optional title.
_LABEL = r"""(?:[^\[\]\\]|\\.|\[(?:[^\[\]\\]|\\.)*\])*"""
_DEST = r"""<[^>\n]*>|(?:[^\s()\\]|\\.|\((?:[^\s()\\]|\\.)*\))*"""
_INLINE_LINK = re.compile(r"(!?)\[(" + _LABEL + r")\]\(\s*(" + _DEST + r""")((?:\s+(?:"[^"\n]*"|'[^'\n]*'|\([^)\n]*\)))?)\s*\)""")
_AUTOLINK = re.compile(r"<([a-zA-Z][a-zA-Z0-9+.\-]{1,31}:[^\s<>]*)>")
_REF_DEF = re.compile(r"^( {0,3}\[[^\]\n]+\]:[ \t]*)(<[^>\n]*>|\S+)(.*)$", re.M)


def safe_url(url: str) -> bool:
    """Whether a link destination is allowed, read the way a browser reads it: HTML entities decoded
    (&#106;avascript:), whitespace and control characters inside it ignored (java\tscript:)."""
    seen = html.unescape(url.strip("<> "))
    seen = "".join(c for c in seen if not c.isspace() and unicodedata.category(c) not in ("Cc", "Cf"))
    m = _SCHEME.match(seen)
    return m is None or m.group(1).lower() in SAFE_SCHEMES


def strip_unsafe_links(markdown: str) -> str:
    """Inline links and images, autolinks and reference definitions whose destination is not allowed
    keep their text only; everything else is unchanged."""
    def inline(m: re.Match) -> str:
        return m.group(0) if safe_url(m.group(3)) else m.group(2)
    # Until nothing changes: a link uncovered by removing another (nested) is checked too.
    out, before = markdown, None
    while out != before:
        before, out = out, _INLINE_LINK.sub(inline, out)
    out = _AUTOLINK.sub(lambda m: m.group(0) if safe_url(m.group(1)) else m.group(1).split(":", 1)[0], out)
    return _REF_DEF.sub(lambda m: m.group(0) if safe_url(m.group(2)) else m.group(1) + "#", out)


def clean_content(raw: str) -> str:
    content = unicodedata.normalize("NFC", (raw or "").replace("\r\n", "\n").replace("\r", "\n"))
    content = "".join(c for c in content if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf"))
    content = strip_unsafe_links(content.strip("\n"))
    if len(content) > CONTENT_MAX:
        raise WrittenError(f"The document is longer than {CONTENT_MAX:,} characters.")
    return content


def file_name(title: str) -> str:
    return safe_filename(f"{title}.md")


def title_of(doc: Document) -> str:
    return doc.name[:-3] if doc.name.lower().endswith(".md") else doc.name


def to_markdown(title: str, content: str) -> str:
    return f"# {title}\n\n{content}\n" if content else f"# {title}\n"


def from_markdown(title: str, markdown: str) -> str:
    """The content as the editor wrote it: the version's text without the title heading added on publish."""
    text = markdown.replace("\r\n", "\n")
    first, _, rest = text.partition("\n")
    if first.strip() == f"# {title}":
        return rest.lstrip("\n").rstrip("\n")
    return text.rstrip("\n")


def categories(db: Session, tenant_id) -> list[str]:
    """The categories in use for this customer (documents and drafts), for the editor's suggestions."""
    used = db.scalars(select(Document.category).where(Document.tenant_id == tenant_id, Document.category.is_not(None))).all()
    used += db.scalars(select(DocumentDraft.category).where(DocumentDraft.tenant_id == tenant_id,
                                                           DocumentDraft.category.is_not(None))).all()
    return sorted(set(used), key=str.casefold)


def _name_taken(db: Session, tenant_id, name: str, document: Document | None) -> bool:
    q = select(Document.id).where(Document.tenant_id == tenant_id, Document.name_key == name.lower())
    if document is not None:
        q = q.where(Document.id != document.id)
    return db.scalar(q) is not None


def publish(db: Session, tenant: Tenant, user_id, *, title: str, category: str | None, content: str,
            note: str | None = None, document: Document | None = None) -> tuple[Document, DocumentVersion]:
    """A new written document (document None) or the next version of one. The version is queued for
    processing like an upload; its approval follows the customer's rules once read."""
    title, category, content = clean_title(title), clean_category(category), clean_content(content)
    if not content.strip():
        raise WrittenError("Write the content before publishing.")
    name = file_name(title)
    data = to_markdown(title, content).encode("utf-8")
    try:
        checked = check_upload(name, data)
    except UploadError as e:
        raise WrittenError(str(e)) from None
    if document is not None and not document.authored:
        raise WrittenError("This document was uploaded or added from a link: it changes with a new upload or Check now.")
    if _name_taken(db, tenant.id, name, document):
        raise WrittenError(f"A document named {title} already exists: choose another title.", 409)
    sha = hashlib.sha256(data).hexdigest()
    versions.lock_content(db, tenant.id, sha)
    duplicate = versions.duplicate_message(db, tenant.id, sha, document)
    if duplicate:
        db.rollback()
        if document is not None and duplicate.startswith("This file is identical to the active version"):
            raise WrittenError("Nothing has changed since the version in use.", 409)
        raise WrittenError(duplicate.replace("This file is", "This content is"), 409)
    if document is None:
        document = Document(tenant_id=tenant.id, name=name, name_key=name.lower(), created_by=user_id,
                            category=category, authored=True)
        db.add(document)
        db.flush()
        default_note = "Written in Mentis"
    else:
        document.name, document.name_key, document.category = name, name.lower(), category
        default_note = "Edited in Mentis"
    version = versions.store_version(db, tenant.id, document, filename=checked.filename, file_type=checked.file_type,
                                     data=data, sha256=checked.sha256, content_type=MIME[checked.file_type],
                                     user_id=user_id, note=(note or "").strip()[:500] or default_note)
    try:
        jobs.enqueue_ingest(str(version.id))
    except Exception:  # noqa: BLE001 - the version is stored; recovery queues it again
        pass
    return document, version


def save_draft(db: Session, tenant: Tenant, user_id, *, draft: DocumentDraft | None, document: Document | None,
               title: str, category: str | None, content: str, form: str) -> DocumentDraft:
    """Create or update a draft; a written document has at most one (its next version)."""
    if document is not None and not document.authored:
        raise WrittenError("Only a document written in Mentis can be edited here.")
    if form not in FORMS:
        form = "blank"
    title = _plain(title)[:TITLE_MAX] or (title_of(document) if document else "Untitled")
    category, content = clean_category(category), clean_content(content)
    if draft is None and document is not None:
        draft = db.scalar(select(DocumentDraft).where(DocumentDraft.document_id == document.id))
    if draft is None:
        if draft_count(db, tenant.id) >= MAX_DRAFTS:
            raise WrittenError(f"This customer already has {MAX_DRAFTS} drafts: publish or discard some first.", 409)
        draft = DocumentDraft(tenant_id=tenant.id, document_id=document.id if document else None, created_by=user_id)
        db.add(draft)
    draft.title, draft.category, draft.content, draft.form = title, category, content, form
    draft.updated_by, draft.updated_at = user_id, utcnow()
    db.commit()
    db.refresh(draft)
    return draft


def drafts(db: Session, tenant_id) -> list[DocumentDraft]:
    return list(db.scalars(select(DocumentDraft).where(DocumentDraft.tenant_id == tenant_id)
                           .order_by(DocumentDraft.updated_at.desc())))


def draft_count(db: Session, tenant_id) -> int:
    return db.scalar(select(func.count()).select_from(DocumentDraft).where(DocumentDraft.tenant_id == tenant_id)) or 0


_HEADING = re.compile(r"^#{1,6}\s")


def source_version(db: Session, document: Document) -> DocumentVersion | None:
    """The version Edit starts from: the one in use, else the newest that is not rejected or failed."""
    vs = db.scalars(select(DocumentVersion).where(DocumentVersion.document_id == document.id)
                    .order_by(DocumentVersion.version.desc())).all()
    active = next((v for v in vs if v.is_active), None)
    return active or next((v for v in vs if v.approval != "rejected" and v.status != "failed"), vs[0] if vs else None)
