"""Embedding chunks and writing them to the tenant's Qdrant collection."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Chunk, Document, DocumentVersion
from app.services import embeddings, lexical, vector_index


def document_title(name: str | None) -> str:
    """A document's name as words: "audit_onboarding_cliente.pptx" -> "audit onboarding cliente"."""
    stem = (name or "").rsplit(".", 1)[0] if "." in (name or "") else (name or "")
    return " ".join(stem.replace("_", " ").replace("-", " ").split())


def chunk_text_for_embedding(chunk: Chunk, title: str = "") -> str:
    """The document's title and the section path give every chunk its context: a short slide
    ("Contacts: Service Manager Elena Russo") is found for "the onboarding Service Manager" too."""
    lead = [title] if title else []
    if chunk.heading:
        first = chunk.text.split("\n", 1)[0]
        if first.startswith("#") and first.lstrip("#").strip() == chunk.heading.rsplit(" > ", 1)[-1]:
            # The chunk starts with its own heading: only the parents are added, it is not embedded twice.
            parent = chunk.heading.rpartition(" > ")[0]
            lead += [parent] if parent else []
        else:
            lead.append(chunk.heading)
    return "\n".join(lead) + "\n\n" + chunk.text if lead else chunk.text


def version_title(db: Session, version: DocumentVersion) -> str:
    return document_title(db.scalar(select(Document.name).where(Document.id == version.document_id)))


def check_model(cfg: dict) -> None:
    if cfg["indexed_model"] and cfg["indexed_model"] != cfg["model"]:
        raise embeddings.EmbeddingModelChanged(
            f"The embedding model changed ({cfg['indexed_model']} → {cfg['model']}). "
            "A Super Admin must run Reindex in Embedding and Qdrant.", public=True,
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
            "Rebuilding the search index failed, so some documents are missing from it: a Super Admin must run "
            "Reindex again in Embedding and Qdrant.", public=True)


def index_version(db: Session, version: DocumentVersion, cfg: dict, active: bool, stop=None, background: bool = False) -> int:
    """(Re)write a version's points. Returns the number of chunks indexed. `background`: in small
    embedding batches, so chat questions do not wait behind it (embeddings.embed)."""
    chunks = db.scalars(select(Chunk).where(Chunk.version_id == version.id).order_by(Chunk.ordinal)).all()
    vector_index.delete_version(version.tenant_id, version.id)
    if not chunks:
        return 0
    title = version_title(db, version)
    texts = [chunk_text_for_embedding(c, title) for c in chunks]
    vectors = embeddings.embed(cfg, texts, stop=stop, retry=True, background=background)
    # The same text, by its words: the BM25 half of the hybrid search (services/lexical).
    vector_index.upsert_chunks(version.tenant_id, version.document_id, version.id, active,
                               [(c.id, v, lexical.document_vector(t)) for c, v, t in zip(chunks, vectors, texts, strict=True)])
    if cfg["indexed_model"] != cfg["model"] or not cfg["indexed_dim"]:
        embeddings.record_index(db, cfg["model"], len(vectors[0]))
        cfg.update(indexed_model=cfg["model"], indexed_dim=len(vectors[0]))
    return len(chunks)
