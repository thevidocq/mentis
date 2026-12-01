"""Retrieval: find the passages that answer a question.

Every hit from Qdrant is re-checked against PostgreSQL (chunk exists, belongs to the expected
tenant and version, version ready and — for answers — active). The database decides; the
index only proposes.
"""

import uuid
from dataclasses import dataclass
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Chunk,
    Document,
    DocumentVersion,
    Tenant,
    VersionPage,
    VersionStatus,
)
from app.services import diversity, embeddings, exact_search, indexing, vector_index


@dataclass
class Passage:
    score: float
    tenant_id: uuid.UUID
    tenant_name: str
    is_general: bool
    document_id: uuid.UUID
    document_name: str
    version_id: uuid.UUID
    version: int
    page_index: int
    page_label: str
    heading: str | None
    text: str
    chunk_id: uuid.UUID | None = None


def _passages(db: Session, hits, *, active_only: bool, version_id=None) -> list[Passage]:
    scores = {uuid.UUID(h.payload["chunk_id"]): h.score for h in hits if h.payload and h.payload.get("chunk_id")}
    if not scores:
        return []
    rows = db.execute(
        select(Chunk, DocumentVersion, Document, Tenant)
        .join(DocumentVersion, DocumentVersion.id == Chunk.version_id)
        .join(Document, Document.id == DocumentVersion.document_id)
        .join(Tenant, Tenant.id == DocumentVersion.tenant_id)
        .where(Chunk.id.in_(scores), Chunk.tenant_id == DocumentVersion.tenant_id,
               DocumentVersion.status == VersionStatus.READY)
    ).all()
    out = []
    for chunk, ver, doc, tenant in rows:
        if active_only and not ver.is_active:
            continue
        if version_id is not None and ver.id != version_id:
            continue
        label = db.scalar(select(VersionPage.label).where(VersionPage.version_id == ver.id, VersionPage.index == chunk.page_index))
        out.append(Passage(score=round(scores[chunk.id], 4), tenant_id=tenant.id, tenant_name=tenant.name, is_general=tenant.is_global,
                           document_id=doc.id, document_name=doc.name, version_id=ver.id, version=ver.version,
                           page_index=chunk.page_index, page_label=label or f"Page {chunk.page_index}",
                           heading=chunk.heading, text=chunk.text, chunk_id=chunk.id))
    return sorted(out, key=lambda p: p.score, reverse=True)


def _vector(hit) -> list[float] | None:
    v = getattr(hit, "vector", None)
    if isinstance(v, dict):  # named vectors: the collection has one
        v = next(iter(v.values()), None)
    return list(v) if isinstance(v, list | tuple) and v else None


def _in_use(db: Session, tenant_id: uuid.UUID) -> list[uuid.UUID]:
    """The tenant's versions in use, from the database (the source of truth)."""
    return list(db.scalars(select(DocumentVersion.id).where(
        DocumentVersion.tenant_id == tenant_id, DocumentVersion.is_active.is_(True),
        DocumentVersion.status == VersionStatus.READY)))


def search_tenants(db: Session, tenant_ids: list[uuid.UUID], question: str | list[str], limit: int = 8,
                   min_score: float = 0.0, variety: str = "off", exact: int = 0) -> list[Passage]:
    """Active documents of the given tenants (the caller decides which tenants, e.g. customer + General).

    `question`: one query, or several (a follow-up alone and with the previous question): each
    passage keeps its best score, so a follow-up finds its passages and a new question is not
    pulled towards the previous one.
    `variety` ("off" | "normal" | "high"): with "normal" or "high", more candidates are read and the
    `limit` passages are chosen to be relevant and different from each other (services/diversity),
    so a question asking two things finds passages for both.
    `exact`: at most this many passages more, that contain the question's rare words as written
    (a command flag, a host name, "syslog": services/exact_search) and the vector search missed.
    """
    cfg = embeddings.get_config(db)
    indexing.check_ready(db, cfg)  # another model's index, or one being rebuilt, would answer wrong
    queries = [question] if isinstance(question, str) else list(dict.fromkeys(question))
    query_vectors = embeddings.embed(cfg, queries)
    pool = diversity.pool_size(limit, variety)
    best, vectors = {}, {}
    all_in_use: list[uuid.UUID] = []
    for tid in tenant_ids:
        in_use = _in_use(db, tid)
        if not in_use:
            continue
        all_in_use += in_use
        for vector in query_vectors:
            for h in vector_index.search(tid, vector, limit=pool, with_vectors=pool > limit, version_ids=in_use):
                if not (h.payload and h.payload.get("chunk_id")):
                    continue
                key = str(uuid.UUID(h.payload["chunk_id"]))
                if key not in best or h.score > best[key].score:
                    best[key] = h
                    vectors[key] = _vector(h)
    hits = list(best.values())
    passages = [p for p in _passages(db, hits, active_only=True) if p.tenant_id in set(tenant_ids) and p.score >= min_score]
    if pool <= limit:
        chosen = passages[:limit]
    else:
        keep = diversity.select([p.score for p in passages], [vectors.get(str(p.chunk_id)) for p in passages], limit, variety)
        chosen = [passages[i] for i in keep]
    if exact > 0:
        # A follow-up's subject may be only in the previous answer ("Who owns it?" after 172.16.30.5):
        # the question's words first, then the last query's (the previous answer, when there is one).
        words = queries[0] if len(queries) == 1 else f"{queries[0]}\n{queries[-1]}"
        chosen += _exact(db, tenant_ids, all_in_use, words, exact, {p.chunk_id for p in chosen})
    return complete_short(db, chosen)


def _exact(db: Session, tenant_ids: list[uuid.UUID], version_ids: list[uuid.UUID], question: str, limit: int,
           chosen: set) -> list[Passage]:
    """The passages with the question's rare words that the vector search did not choose."""
    found = [(cid, w) for cid, w in exact_search.search(db, tenant_ids, version_ids, question, limit + len(chosen))
             if cid not in chosen][:limit]
    if not found:
        return []
    order = {cid: i for i, (cid, _) in enumerate(found)}
    # Scored at the minimum: they come after the vector results, in their own order.
    hits = [SimpleNamespace(payload={"chunk_id": str(cid)}, score=0.0) for cid, _ in found]
    passages = [p for p in _passages(db, hits, active_only=True) if p.tenant_id in set(tenant_ids)]
    return sorted(passages, key=lambda p: order[p.chunk_id])


SHORT_DOC_CHUNKS = 4      # a document of at most this many chunks ...
SHORT_DOC_CHARS = 4000    # ... and characters is read whole when one of its passages is found


def complete_short(db: Session, passages: list[Passage]) -> list[Passage]:
    """A short document found by one passage comes whole: its other passages follow that one, in
    document order. Otherwise the model sees "Turni SOC" without the contacts table of the same page
    and writes "the documentation does not give the CISO's number"."""
    seen = {p.chunk_id for p in passages}
    out: list[Passage] = []
    done: set[uuid.UUID] = set()
    for p in passages:
        out.append(p)
        if p.version_id in done:
            continue
        done.add(p.version_id)
        chunks = db.scalars(select(Chunk).where(Chunk.version_id == p.version_id, Chunk.tenant_id == p.tenant_id)
                            .order_by(Chunk.ordinal)).all()
        if len(chunks) > SHORT_DOC_CHUNKS or sum(c.chars for c in chunks) > SHORT_DOC_CHARS:
            continue
        for c in chunks:
            if c.id in seen:
                continue
            seen.add(c.id)
            label = db.scalar(select(VersionPage.label).where(VersionPage.version_id == p.version_id, VersionPage.index == c.page_index))
            out.append(Passage(score=p.score, tenant_id=p.tenant_id, tenant_name=p.tenant_name, is_general=p.is_general,
                               document_id=p.document_id, document_name=p.document_name, version_id=p.version_id,
                               version=p.version, page_index=c.page_index, page_label=label or f"Page {c.page_index}",
                               heading=c.heading, text=c.text, chunk_id=c.id))
    return out


def search_version(db: Session, version: DocumentVersion, question: str, limit: int = 5) -> list[Passage]:
    """One version, active or not: the preview's "test a question"."""
    cfg = embeddings.get_config(db)
    indexing.check_model(cfg)  # a question embedded with another model would match nothing sensible
    [vector] = embeddings.embed(cfg, [question])
    hits = vector_index.search(version.tenant_id, vector, limit=limit, version_id=version.id)
    # Drop passages with no real similarity, so the admin sees "nothing found" instead of noise.
    return [p for p in _passages(db, hits, active_only=False, version_id=version.id) if p.score > 0.05][:limit]
