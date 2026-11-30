"""Embedding chunks and writing them to the tenant's Qdrant collection."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Chunk, DocumentVersion
from app.services import embeddings, vector_index


def chunk_text_for_embedding(chunk: Chunk) -> str:
    # The section path gives every chunk its context ("Ransomware > Tier 2 > Contacts").
    if not chunk.heading:
        return chunk.text
    first = chunk.text.split("\n", 1)[0]
    if first.startswith("#") and first.lstrip("#").strip() == chunk.heading.rsplit(" > ", 1)[-1]:
        # The chunk starts with its own heading: only the parents are added, it is not embedded twice.
        parent = chunk.heading.rpartition(" > ")[0]
        return f"{parent}\n\n{chunk.text}" if parent else chunk.text
    return f"{chunk.heading}\n\n{chunk.text}"


def check_model(cfg: dict) -> None:
    if cfg["indexed_model"] and cfg["indexed_model"] != cfg["model"]:
        raise embeddings.EmbeddingModelChanged(
            f"The embedding model changed ({cfg['indexed_model']} → {cfg['model']}). "
            "A super-admin must run Reindex in Embedding and Qdrant.", public=True,
        )


JOB_HOURS = {"reindex": 6, "reprocess": 12}  # the worker's job timeouts: a state older than this is stale


def job_active(key: str, state: dict | None) -> bool:
    """Queued or running, and recent: a worker killed mid-job (restart, deploy, timeout) leaves its
    state "running" for ever; past the job timeout it no longer counts, so a new run can start."""
    from datetime import datetime, timedelta

    from app.models.base import utcnow

    if not state or state.get("status") not in ("queued", "running"):
        return False
    stamp = state.get("updated_at") or state.get("requested_at")
    try:
        when = datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return False  # a state written before timestamps existed
    if when.tzinfo is None:
        when = when.replace(tzinfo=utcnow().tzinfo)
    return utcnow() - when < timedelta(hours=JOB_HOURS.get(key, 6))


def check_ready(db: Session, cfg: dict) -> None:
    """Answers only from a complete index: not while it is rebuilt, nor after a rebuild that failed
    once the index was cleared (some documents would be missing without notice)."""
    from app.models import PlatformSetting

    check_model(cfg)
    row = db.get(PlatformSetting, "reindex")
    state = (row.value or {}) if row else {}
    if job_active("reindex", state) and state.get("blocking"):
        done, total = state.get("done") or 0, state.get("total") or 0
        raise embeddings.EmbeddingModelChanged(
            f"The search index is being rebuilt ({done} of {total} documents): answers resume when it finishes.", public=True)
    if state.get("blocking"):  # failed, or interrupted, after the index was cleared
        raise embeddings.EmbeddingModelChanged(
            "Rebuilding the search index failed, so some documents are missing from it: a super-admin must run "
            "Reindex again in Embedding and Qdrant.", public=True)


def index_version(db: Session, version: DocumentVersion, cfg: dict, active: bool, stop=None) -> int:
    """(Re)write a version's points. Returns the number of chunks indexed."""
    chunks = db.scalars(select(Chunk).where(Chunk.version_id == version.id).order_by(Chunk.ordinal)).all()
    vector_index.delete_version(version.tenant_id, version.id)
    if not chunks:
        return 0
    vectors = embeddings.embed(cfg, [chunk_text_for_embedding(c) for c in chunks], stop=stop, retry=True)
    vector_index.upsert_chunks(version.tenant_id, version.document_id, version.id, active,
                               [(c.id, v) for c, v in zip(chunks, vectors, strict=True)])
    if cfg["indexed_model"] != cfg["model"] or not cfg["indexed_dim"]:
        embeddings.record_index(db, cfg["model"], len(vectors[0]))
        cfg.update(indexed_model=cfg["model"], indexed_dim=len(vectors[0]))
    return len(chunks)
