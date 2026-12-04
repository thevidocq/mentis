"""Retrieval: find the passages that answer a question.

Every hit from Qdrant is re-checked against PostgreSQL (chunk exists, belongs to the expected
tenant and version, version ready and — for answers — active). The database decides; the
index only proposes.
"""

import logging
import time
import uuid
from dataclasses import dataclass
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    Chunk,
    Document,
    DocumentVersion,
    Tenant,
    VersionPage,
    VersionStatus,
)
from app.services import diversity, embeddings, indexing, lexical, reranker, search_settings, vector_index

_log = logging.getLogger("mentis.retrieval")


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
    keywords: bool = False  # found by its words (BM25), not only by meaning
    rerank: float | None = None  # the reranker's score (0-1), when it read this passage
    found_in_round: int | None = None  # added by the search planner, in that round (services/search_plan)
    completes: uuid.UUID | None = None  # the passage (chunk id) whose short document this one completes (complete_short)
    whole: bool = False  # its document is short and comes whole (complete_short): every passage of it is kept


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
    if isinstance(v, dict):  # named vectors: the dense one is "" (the BM25 one is sparse)
        v = v.get("", next(iter(v.values()), None))
    return list(v) if isinstance(v, list | tuple) and v else None


def _in_use(db: Session, tenant_id: uuid.UUID) -> list[uuid.UUID]:
    """The tenant's versions in use, from the database (the source of truth)."""
    return list(db.scalars(select(DocumentVersion.id).where(
        DocumentVersion.tenant_id == tenant_id, DocumentVersion.is_active.is_(True),
        DocumentVersion.status == VersionStatus.READY)))


RRF_K = 60  # Reciprocal Rank Fusion constant (Cormack, Clarke & Büttcher, SIGIR 2009)


def fuse(rankings: list[list[str]]) -> dict[str, float]:
    """Reciprocal Rank Fusion: each list adds 1 / (RRF_K + rank) to the items it ranks. The standard
    way to merge a search by meaning and a search by words, whose scores are not comparable."""
    out: dict[str, float] = {}
    for ranking in rankings:
        for rank, key in enumerate(ranking, start=1):
            out[key] = out.get(key, 0.0) + 1.0 / (RRF_K + rank)
    return out


def _hybrid(tid, queries: list[str], query_vectors: list[list[float]], limit: int, min_score: float, *,
            with_vectors: bool = False, **where) -> tuple[list[list[str]], dict[str, object], dict[str, float], set[str]]:
    """One tenant, each query by meaning and by words (BM25): the rankings to fuse, the hits by chunk,
    the best similarity of each chunk found by meaning, and the chunks found by words."""
    rankings, hits, dense, words = [], {}, {}, set()
    for text, vector in zip(queries, query_vectors, strict=True):
        found = [h for h in vector_index.search(tid, vector, limit=limit, with_vectors=with_vectors, **where)
                 if h.score >= min_score and h.payload and h.payload.get("chunk_id")]
        by_words = [h for h in vector_index.keyword_search(tid, lexical.query_vector(text), limit=limit,
                                                           with_vectors=with_vectors, **where)
                    if h.payload and h.payload.get("chunk_id")]
        for group, is_words in ((found, False), (by_words, True)):
            ranking = []
            for h in group:
                key = str(uuid.UUID(h.payload["chunk_id"]))
                ranking.append(key)
                hits.setdefault(key, h)
                if _vector(h) is not None and _vector(hits[key]) is None:
                    hits[key] = h
                if is_words:
                    words.add(key)
                else:
                    dense[key] = max(dense.get(key, 0.0), h.score)
            rankings.append(ranking)
    return rankings, hits, dense, words


def _fused_passages(db: Session, rankings, hits, dense, words, *, active_only: bool, version_id=None):
    """The passages in fused order, each with its similarity (0 when found by words only), its
    fused relevance (0-1) and its dense vector."""
    fused = fuse(rankings)
    if not fused:
        return [], [], []
    top = max(fused.values())
    points = [SimpleNamespace(payload={"chunk_id": k}, score=round(dense.get(k, 0.0), 4)) for k in fused]
    passages = _passages(db, points, active_only=active_only, version_id=version_id)
    for p in passages:
        p.keywords = str(p.chunk_id) in words
    passages.sort(key=lambda p: fused[str(p.chunk_id)], reverse=True)
    return (passages, [fused[str(p.chunk_id)] / top for p in passages],
            [_vector(hits[str(p.chunk_id)]) for p in passages])


def search_tenants(db: Session, tenant_ids: list[uuid.UUID], question: str | list[str], limit: int = 8,
                   min_score: float = 0.0, variety: str = "off", trace: dict | None = None,
                   on_stage=None, rerank: bool = True, version_ids: set | None = None) -> list[Passage]:
    """Active documents of the given tenants (the caller decides which tenants, e.g. customer + General).

    Hybrid search: by meaning (the embedding model) and by words (BM25, services/lexical), merged by
    Reciprocal Rank Fusion. A passage found only by words (a command flag, a host, an ID, an
    acronym) comes in even with a low similarity; `min_score` applies to the search by meaning.
    `question`: one query, or several (a follow-up alone, with the previous question, with the start
    of the previous answer): every ranking of every query is fused, so a follow-up finds its
    passages and a new question is not pulled towards the previous one.
    `variety` ("off" | "normal" | "high"): with "normal" or "high", more candidates are read and the
    `limit` passages are chosen to be relevant and different from each other (services/diversity),
    so a question asking two things finds passages for both.
    `version_ids`: only these document versions (in use) are read: a planner search pointed at one
    document (services/search_plan).
    `rerank`: False for the planner's searches (services/search_plan): the reranker reads the
    question, which does not name what those searches look for.
    `trace`: filled with how the passages were found, step by step (metadata only, never text), for
    the `chat.retrieved` log event (see `trace_passages`).
    """
    t = trace if trace is not None else {}
    t0 = time.monotonic()
    cfg = embeddings.get_config(db)
    indexing.check_ready(db, cfg)  # another model's index, or one being rebuilt, would answer wrong
    queries = [question] if isinstance(question, str) else list(dict.fromkeys(question))
    query_vectors = embeddings.embed(cfg, queries)
    t["embed_ms"] = _ms(t0)
    pool = diversity.pool_size(limit, variety)
    # The reranker chooses among its candidates: each ranking must hold at least that many. It reads
    # the platform value (Embedding page) and never fewer than the passages kept (0.9.9).
    n_rerank = search_settings.reranker_reads(db, limit)
    fetch = max(pool, n_rerank) if rerank and reranker.enabled() else pool
    t.update({"queries": len(queries), "tenants": len(tenant_ids), "limit": limit, "variety": variety,
              "min_score": min_score, "candidates_per_search": fetch})
    t1 = time.monotonic()
    rankings, hits, dense, words = [], {}, {}, set()
    searched = 0
    for tid in tenant_ids:
        in_use = _in_use(db, tid)
        if version_ids is not None:
            in_use = [v for v in in_use if v in version_ids]
        if not in_use:
            continue
        searched += 1
        r, h, d, w = _hybrid(tid, queries, query_vectors, fetch, min_score, with_vectors=pool > limit, version_ids=in_use)
        rankings += r
        hits.update({k: v for k, v in h.items() if k not in hits})
        for k, v in d.items():
            dense[k] = max(dense.get(k, 0.0), v)
        words |= w
    passages, relevance, vectors = _fused_passages(db, rankings, hits, dense, words, active_only=True)
    keep = [i for i, p in enumerate(passages) if p.tenant_id in set(tenant_ids)]
    passages, relevance, vectors = [passages[i] for i in keep], [relevance[i] for i in keep], [vectors[i] for i in keep]
    t.update({"tenants_searched": searched, "by_meaning": len(dense), "by_words": len(words),
              "by_both": len(words & set(dense)), "fused": len(passages), "search_ms": _ms(t1)})
    # A follow-up is read with the question before it ("Con che protocollo?" alone means nothing).
    subject = queries[1] if len(queries) > 1 else queries[0]
    if rerank:
        passages, relevance, vectors = _reranked(subject, passages, relevance, vectors, t, on_stage, n=n_rerank)
    else:
        t["reranker"] = {"state": "not used"}
    if pool <= limit:
        chosen = passages[:limit]
        t["chosen_by"] = "rank"
    else:
        chosen = [passages[i] for i in diversity.select(relevance[:pool], vectors[:pool], limit, variety)]
        t["chosen_by"] = "mmr"
    t["chosen"] = len(chosen)
    out = complete_short(db, chosen)
    t.update({"completed": len(out) - len(chosen), "passages": len(out), "total_ms": _ms(t0)})
    t["list"] = trace_passages(out)
    _log.info("retrieval: %d tenant(s), %d by meaning, %d by words, %d fused, reranker %s, %d chosen (%s), "
              "%d completed, %d passages, %d ms", searched, t["by_meaning"], t["by_words"], t["fused"],
              t.get("reranker", {}).get("state"), t["chosen"], t["chosen_by"], t["completed"],
              t["passages"], t["total_ms"])
    return out


def _ms(since: float) -> int:
    return int((time.monotonic() - since) * 1000)


def trace_passages(passages: list[Passage]) -> list[dict]:
    """The passages given to the model, as metadata (never their text): document, version, page or
    section, customer, how each was found and its scores."""
    return [{"n": i, "document": p.document_name, "version": p.version, "page": p.page_label or None,
             "section": (p.heading or "")[:80] or None, "tenant": p.tenant_name, "general": p.is_general,
             "meaning": round(p.score, 4) if p.score else 0.0, "words": p.keywords,
             "rerank": p.rerank, "round": p.found_in_round, "chunk_id": str(p.chunk_id) if p.chunk_id else None}
            for i, p in enumerate(passages, start=1)]


def rerank_text(p: Passage) -> str:
    """What the reranker reads: the passage with its document and section, as the model will."""
    return "\n".join(x for x in (p.document_name, p.heading, p.text) if x)


def _reranked(question: str, passages: list[Passage], relevance: list[float], vectors: list, trace: dict | None = None,
              on_stage=None, n: int | None = None):
    """The first `reranker_candidates` passages reordered by the reranker (services/reranker), its
    score as their relevance; the rest after them. Unchanged when the reranker is off or fails."""
    t = trace if trace is not None else {}
    n = n or get_settings().reranker_candidates
    head = passages[:n]
    if not reranker.enabled() or not head:
        t["reranker"] = {"state": "off" if not reranker.enabled() else "nothing to read"}
        return passages, relevance, vectors
    if on_stage:
        on_stage("rerank")  # the step the User sees (services/answer_progress)
    t0 = time.monotonic()
    scores = reranker.rerank(question, [rerank_text(p) for p in head])
    if scores is None:
        # Failed, timed out or incomplete (the reason is in the container log, mentis.reranker).
        t["reranker"] = {"state": "failed", "read": len(head), "ms": _ms(t0)}
        return passages, relevance, vectors
    t["reranker"] = {"state": "ok", "read": len(head), "ms": _ms(t0),
                     "best": [round(x, 4) for x in sorted(scores, reverse=True)[:3]]}
    for p, score in zip(head, scores, strict=True):
        p.rerank = round(score, 4)
    order = sorted(range(len(head)), key=lambda i: scores[i], reverse=True)
    return ([head[i] for i in order] + passages[n:], [scores[i] for i in order] + [0.0] * len(passages[n:]),
            [vectors[i] for i in order] + vectors[n:])


def search_version(db: Session, version: DocumentVersion, question: str, limit: int = 5) -> list[Passage]:
    """One version, active or not: the preview's "test a question", with the chat's hybrid search."""
    cfg = embeddings.get_config(db)
    indexing.check_model(cfg)  # a question embedded with another model would match nothing sensible
    vectors = embeddings.embed(cfg, [question])
    # Passages with no real similarity are dropped unless their words match: the admin sees
    # "nothing found" instead of noise.
    n = search_settings.reranker_reads(db, limit)
    r, h, d, w = _hybrid(version.tenant_id, [question], vectors, n, 0.05, version_id=version.id)
    passages, relevance, vecs = _fused_passages(db, r, h, d, w, active_only=False, version_id=version.id)
    passages, _, _ = _reranked(question, passages, relevance, vecs, n=n)
    return passages[:limit]


SHORT_DOC_CHUNKS = 4      # a document of at most this many chunks ...
SHORT_DOC_CHARS = 4000    # ... and characters is read whole when one of its passages is found


def complete_short(db: Session, passages: list[Passage]) -> list[Passage]:
    """A short document found by one passage comes whole: its other passages follow that one, in
    document order. Otherwise the model sees "Turni SOC" without the contacts table of the same page
    and writes "the documentation does not give the CISO's number"."""
    seen = {p.chunk_id for p in passages}
    by_id = {p.chunk_id: p for p in passages}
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
        p.whole = True
        for c in chunks:
            if c.id in seen:
                if c.id in by_id:
                    by_id[c.id].whole = True  # found by the search too: still part of the whole document (0.9.8)
                continue
            seen.add(c.id)
            label = db.scalar(select(VersionPage.label).where(VersionPage.version_id == p.version_id, VersionPage.index == c.page_index))
            out.append(Passage(score=p.score, tenant_id=p.tenant_id, tenant_name=p.tenant_name, is_general=p.is_general,
                               document_id=p.document_id, document_name=p.document_name, version_id=p.version_id,
                               version=p.version, page_index=c.page_index, page_label=label or f"Page {c.page_index}",
                               heading=c.heading, text=c.text, chunk_id=c.id, completes=p.chunk_id, whole=True))
    return out


