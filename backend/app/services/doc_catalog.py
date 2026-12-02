"""The catalog of a chat's documents, for the search planner (services/search_plan).

Metadata routing (the "self-query" / "auto-retrieval" of LangChain and LlamaIndex): the planner
reads the list of documents in use, with the headings of their sections, and can point a search at
the document that should hold what is missing ("EDR Windows server" in the SOC FAQ) instead of
hoping it ranks first among many documents that share the words. Names and headings only: never a
passage's text. The search stays restricted to the chat's customers and to versions in use.
"""

import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Chunk, Document, DocumentVersion, Tenant
from app.models.document import VersionStatus

MAX_DOCUMENTS = 400   # documents listed (the most recent first beyond that)
MAX_HEADINGS = 8      # section headings per document
HEADING_CHARS = 80


@dataclass
class Entry:
    ref: str                 # "D1", "D2"…: what the planner names (two customers may have the same file name)
    version_id: uuid.UUID
    name: str
    customer: str
    headings: list[str] = field(default_factory=list)


def build(db: Session, tenant_ids: list[uuid.UUID]) -> list[Entry]:
    """The documents in use of these customers, with their first section headings."""
    rows = db.execute(
        select(DocumentVersion.id, Document.name, Tenant.name)
        .join(Document, Document.id == DocumentVersion.document_id)
        .join(Tenant, Tenant.id == DocumentVersion.tenant_id)
        .where(DocumentVersion.tenant_id.in_(tenant_ids), DocumentVersion.is_active.is_(True),
               DocumentVersion.status == VersionStatus.READY)
        .order_by(Tenant.name, Document.name)
    ).all()[:MAX_DOCUMENTS]
    if not rows:
        return []
    headings: dict[uuid.UUID, list[str]] = {}
    for vid, heading in db.execute(
            select(Chunk.version_id, Chunk.heading)
            .where(Chunk.version_id.in_([r[0] for r in rows]), Chunk.heading.is_not(None))
            .order_by(Chunk.version_id, Chunk.ordinal)):
        got = headings.setdefault(vid, [])
        h = " ".join(heading.split())[:HEADING_CHARS]
        if h and h not in got and len(got) < MAX_HEADINGS:
            got.append(h)
    return [Entry(f"D{i}", vid, name, customer, headings.get(vid, []))
            for i, (vid, name, customer) in enumerate(rows, start=1)]
