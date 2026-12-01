"""Exact-term search: the passages that contain the rare words of the question as written.

The vector search finds passages by meaning. A command flag (`-PurgeType HardDelete`), a host
name (NTR-DC01), an address, a rule or ticket ID or a log type ("syslog") has little meaning for
the embedding model: the passage that contains it can rank below eight passages on the same topic
and never reach the model, which then answers "not found" although the word is in the document.

Here each word of the question is looked up as written (case-insensitive substring, a trigram
index on PostgreSQL, migration 0020). Only rare words count: a word found in many passages
("firewall", "cliente") says nothing about which one answers. The passages that contain the rarest
words come first; the caller adds the few best to the vector results (retrieval.search_tenants).
"""

import re
import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import Chunk

# Words of the question, technical forms kept whole: NTR-DC01, 10.20.1.10, svc_backup, mail.example.
_WORD = re.compile(r"\w(?:[\w.\-/:@]*\w)?")
# Frequent words of questions that never identify a passage (Italian and English).
_STOP = frozenset("""
    alla alle allo anche ancora come con cosa cose dalla dalle dallo degli della delle dello dentro devo deve
    dove dopo ecco essere fare fino hanno loro mentre nella nelle nello nostro ogni oppure perché però posso
    può prima qual quale quali quando quanti quanto quella quelle quello questa queste questo sono stato sulla
    sulle tutti tutto una uno vengono viene come chi cosa sempre senza secondo sopra sotto tra fra
    about after also and are been before being both but can could does doing done each from have having here
    how into more most must not only other over should some such than that the their them then there these
    they this those through under until very was were what when where which while who why will with would
    your you
""".split())
MAX_TERMS = 8          # words looked up per question
RARE_SHARE = 0.05      # a word in more than this share of the passages (and more than RARE_MIN) is common
RARE_MIN = 3


def terms(question: str) -> list[str]:
    """The question's candidate words, lowercased, in order: at least 4 characters, or 3 with a digit
    ("P1" and "443" are too short to tell passages apart; "dc01" is not)."""
    out: list[str] = []
    for w in _WORD.findall(question or ""):
        w = w.lower().strip(".-/:@")
        if w in _STOP or w in out:
            continue
        if len(w) >= 4 or (len(w) >= 3 and any(c.isdigit() for c in w)):
            out.append(w)
    return out[:MAX_TERMS]


def _like(term: str):
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return Chunk.text.ilike(f"%{escaped}%", escape="\\")


def search(db: Session, tenant_ids: list[uuid.UUID], version_ids: list[uuid.UUID], question: str,
           limit: int) -> list[tuple[uuid.UUID, float]]:
    """(chunk id, weight) of the passages of these versions that contain the rarest words of the
    question, best first. The weight is the sum of 1/frequency of the words each one contains."""
    words = terms(question)
    if not words or not version_ids or limit <= 0:
        return []
    scope = (Chunk.tenant_id.in_(tenant_ids), Chunk.version_id.in_(version_ids))
    total = db.scalar(select(func.count()).select_from(Chunk).where(*scope)) or 0
    if not total:
        return []
    common = max(RARE_MIN, int(total * RARE_SHARE))
    rare: dict[str, int] = {}
    for w in words:
        n = db.scalar(select(func.count()).select_from(Chunk).where(*scope, _like(w))) or 0
        if 0 < n <= common:
            rare[w] = n
    if not rare:
        return []
    rows = db.execute(select(Chunk.id, Chunk.text).where(*scope, or_(*(_like(w) for w in rare)))).all()
    scored = []
    for chunk_id, text in rows:
        low = text.lower()
        weight = sum(1 / n for w, n in rare.items() if w in low)
        if weight:
            scored.append((chunk_id, round(weight, 4)))
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:limit]
