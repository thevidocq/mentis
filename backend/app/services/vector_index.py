"""Qdrant index: one collection per tenant, one point per chunk.

Payload: tenant_id, document_id, version_id, chunk_id, active.
PostgreSQL stays the source of truth: search results are re-checked against the database,
so a stale `active` flag in Qdrant can never surface a version that is not in use.
"""

import os
import uuid
from functools import lru_cache

from qdrant_client import QdrantClient, models

from app.core.config import get_settings
from app.services import lexical
from app.services import retry as _retry

_override: QdrantClient | None = None


class VectorIndexError(RuntimeError):
    """`public` marks a message safe to show to Users and Tenant Admins."""

    def __init__(self, message: str, public: bool = False):
        super().__init__(message)
        self.public = public


def set_client(client: QdrantClient | None) -> None:
    global _override
    _override = client


@lru_cache
def _default() -> QdrantClient:
    s = get_settings()
    return QdrantClient(url=s.qdrant_url, api_key=s.qdrant_api_key, timeout=30)


def client() -> QdrantClient:
    return _override or _default()


def collection_name(tenant_id) -> str:
    return f"mentis_{uuid.UUID(str(tenant_id)).hex}"


def _match(key: str, value) -> models.FieldCondition:
    return models.FieldCondition(key=key, match=models.MatchValue(value=str(value) if isinstance(value, uuid.UUID) else value))


def ensure_collection(tenant_id, dim: int) -> str:
    name = collection_name(tenant_id)
    c = client()
    if c.collection_exists(name):
        size = c.get_collection(name).config.params.vectors.size
        if size != dim:
            raise VectorIndexError(f"The embedding model changed (vector size {size} → {dim}). Reindex from Embedding and Qdrant.",
                                   public=True)
        return name
    # Vectors on disk (memory-mapped): the index grows with the documents without growing the RAM it
    # needs; the HNSW graph stays in memory, so searches stay fast.
    # Each passage has two vectors: its meaning (dense, from the embedding model) and its words
    # (sparse BM25, services/lexical; Qdrant computes the IDF over this customer's passages).
    c.create_collection(name, vectors_config=models.VectorParams(size=dim, distance=models.Distance.COSINE, on_disk=True),
                        sparse_vectors_config={lexical.NAME: models.SparseVectorParams(modifier=models.Modifier.IDF)})
    for key in ("document_id", "version_id"):
        c.create_payload_index(name, key, models.PayloadSchemaType.KEYWORD)
    c.create_payload_index(name, "active", models.PayloadSchemaType.BOOL)
    return name


def has_keywords(name: str) -> bool:
    """Whether a collection has the BM25 vectors (created by 0.7.8 or later, or by a Reindex)."""
    sparse = client().get_collection(name).config.params.sparse_vectors or {}
    return lexical.NAME in sparse


def upsert_chunks(tenant_id, document_id, version_id, active: bool,
                  chunks: list[tuple[uuid.UUID, list[float], models.SparseVector]]) -> None:
    """`chunks`: (chunk id, dense vector, BM25 vector). In a collection created before BM25 the
    words are left out (search by meaning only) until a Reindex rebuilds it."""
    if not chunks:
        return
    try:
        name = ensure_collection(tenant_id, len(chunks[0][1]))
        words = has_keywords(name)
        points = [
            models.PointStruct(id=str(chunk_id), vector={"": vec, lexical.NAME: sparse} if words else vec, payload={
                "tenant_id": str(tenant_id), "document_id": str(document_id), "version_id": str(version_id),
                "chunk_id": str(chunk_id), "active": active,
            })
            for chunk_id, vec, sparse in chunks
        ]
        for i in range(0, len(points), 256):
            # Qdrant restarting or overloaded: a few more attempts before the version fails.
            _retry.run(lambda part=points[i : i + 256]: client().upsert(name, points=part, wait=True),
                       lambda e: not isinstance(e, VectorIndexError), "qdrant upsert")
    except VectorIndexError:
        raise
    except Exception as e:  # noqa: BLE001 - the raw reply may carry the service address
        raise VectorIndexError(f"The vector index (Qdrant) could not be updated: {e.__class__.__name__}") from e


def _exists(tenant_id) -> bool:
    return client().collection_exists(collection_name(tenant_id))


def delete_version(tenant_id, version_id) -> None:
    try:
        if _exists(tenant_id):
            client().delete(collection_name(tenant_id), points_selector=models.Filter(must=[_match("version_id", version_id)]),
                            wait=True)
    except Exception as e:  # noqa: BLE001 - the raw reply may carry the service address
        raise VectorIndexError(f"The vector index (Qdrant) could not be updated: {e.__class__.__name__}") from e


def delete_points(tenant_id, chunk_ids: list) -> None:
    """Points by chunk id (a version read again: its previous chunks)."""
    if not chunk_ids:
        return
    try:
        if _exists(tenant_id):
            ids = [str(c) for c in chunk_ids]
            for i in range(0, len(ids), 1000):
                client().delete(collection_name(tenant_id), points_selector=models.PointIdsList(points=ids[i:i + 1000]), wait=True)
    except Exception as e:  # noqa: BLE001 - the raw reply may carry the service address
        raise VectorIndexError(f"The vector index (Qdrant) could not be updated: {e.__class__.__name__}") from e


def delete_document(tenant_id, document_id) -> None:
    if _exists(tenant_id):
        client().delete(collection_name(tenant_id), points_selector=models.Filter(must=[_match("document_id", document_id)]), wait=True)


def tenant_collections() -> dict[str, str]:
    """Collection name -> tenant id (hex) for the collections Mentis created."""
    names = [c.name for c in client().get_collections().collections]
    return {n: n[len("mentis_"):] for n in names if n.startswith("mentis_") and len(n) == len("mentis_") + 32}


def version_ids(tenant_id) -> set[str]:
    """Every version id with points in the tenant's collection (payload only, no vectors)."""
    if not _exists(tenant_id):
        return set()
    out: set[str] = set()
    offset = None
    while True:
        points, offset = client().scroll(collection_name(tenant_id), limit=2048, offset=offset,
                                         with_payload=["version_id"], with_vectors=False)
        out.update(str(p.payload.get("version_id")) for p in points if p.payload)
        if offset is None:
            return out


def point_versions(tenant_id) -> dict[str, str]:
    """Every point id (= chunk id) in the tenant's collection, with its version id (no vectors)."""
    if not _exists(tenant_id):
        return {}
    out: dict[str, str] = {}
    offset = None
    while True:
        points, offset = client().scroll(collection_name(tenant_id), limit=2048, offset=offset,
                                         with_payload=["version_id"], with_vectors=False)
        out.update((str(p.id), str((p.payload or {}).get("version_id"))) for p in points)
        if offset is None:
            return out


def move_vectors_to_disk(name: str) -> bool:
    """Collections created before 0.3.5 keep vectors in RAM: move them to disk (Qdrant rebuilds the
    segments in the background; searches keep working). True when a change was requested."""
    params = client().get_collection(name).config.params.vectors
    if getattr(params, "on_disk", None):
        return False
    client().update_collection(name, vectors_config={"": models.VectorParamsDiff(on_disk=True)})
    return True


def delete_collection(name: str) -> None:
    client().delete_collection(name)


def delete_tenant(tenant_id) -> None:
    if _exists(tenant_id):
        client().delete_collection(collection_name(tenant_id))


def sync_active(tenant_id, document_id, active_version_id) -> None:
    """Mark only `active_version_id` as active among a document's points (None = no active version)."""
    try:
        if not _exists(tenant_id):
            return
        name = collection_name(tenant_id)
        if active_version_id is not None:
            client().set_payload(name, payload={"active": True}, wait=True,
                                 points=models.Filter(must=[_match("version_id", active_version_id)]))
        others = models.Filter(must=[_match("document_id", document_id)],
                               must_not=[_match("version_id", active_version_id)] if active_version_id else None)
        client().set_payload(name, payload={"active": False}, points=others, wait=True)
    except Exception as e:  # noqa: BLE001 - callers report it; the database change is not committed
        raise VectorIndexError(f"The vector index (Qdrant) could not be updated: {e.__class__.__name__}") from e


def _filter(tenant_id, version_id, active_only: bool, version_ids: list | None) -> models.Filter | None:
    must = [_match("tenant_id", tenant_id)]
    if version_id is not None:
        must.append(_match("version_id", version_id))
    elif version_ids is not None:
        if not version_ids:
            return None
        must.append(models.FieldCondition(key="version_id", match=models.MatchAny(any=[str(v) for v in version_ids])))
    elif active_only:
        must.append(_match("active", True))
    return models.Filter(must=must)


def search(tenant_id, vector: list[float], limit: int, version_id=None, active_only: bool = True,
           with_vectors: bool = False, version_ids: list | None = None) -> list[models.ScoredPoint]:
    """By meaning. Raises VectorIndexError when Qdrant is unreachable or refuses the query (e.g. wrong
    vector size).

    `version_ids`: the versions in use, as the database says: the search is limited to them, so a
    stale `active` flag in the index can neither hide a version in use nor show another one."""
    flt = _filter(tenant_id, version_id, active_only, version_ids)
    if flt is None:
        return []
    try:
        if not _exists(tenant_id):
            return []
        return client().query_points(collection_name(tenant_id), query=vector, query_filter=flt,
                                     limit=limit, with_payload=True, with_vectors=with_vectors).points
    except Exception as e:  # noqa: BLE001 - connection errors and Qdrant rejections alike
        raise VectorIndexError(f"The vector index (Qdrant) could not be searched: {e.__class__.__name__}") from None


def keyword_search(tenant_id, query: models.SparseVector, limit: int, version_id=None, active_only: bool = True,
                   with_vectors: bool = False, version_ids: list | None = None) -> list[models.ScoredPoint]:
    """By words (BM25), same filters as `search`. Empty for a collection without BM25 vectors (built
    before 0.7.8: a Reindex adds them) and for a query without words."""
    flt = _filter(tenant_id, version_id, active_only, version_ids)
    if flt is None or not query.indices:
        return []
    try:
        name = collection_name(tenant_id)
        if not _exists(tenant_id) or not has_keywords(name):
            return []
        # The dense vector ("") is returned for the variety choice (services/diversity), not the sparse one.
        return client().query_points(name, query=query, using=lexical.NAME, query_filter=flt, limit=limit,
                                     with_payload=True, with_vectors=[""] if with_vectors else False).points
    except Exception as e:  # noqa: BLE001 - connection errors and Qdrant rejections alike
        raise VectorIndexError(f"The vector index (Qdrant) could not be searched: {e.__class__.__name__}") from None


def stats() -> dict:
    """`without_keywords`: collections built before BM25 (search by meaning only until a Reindex)."""
    c = client()
    names = [col.name for col in c.get_collections().collections if col.name.startswith("mentis_")]
    return {"collections": len(names), "points": sum(c.count(n, exact=False).count for n in names),
            "without_keywords": sum(1 for n in names if not has_keywords(n))}


# A forked job process gets its own Qdrant client instead of the parent's HTTP connections.
if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_default.cache_clear)
