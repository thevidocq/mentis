"""Linked passages: a second search hop over the identifiers of the best passages.

"Is the customer portal reachable from the internet, and on which port?" needs two documents: the
asset inventory says the portal is NTR-WEB01, 172.16.30.5; the firewall rules allow 443 to
172.16.30.5, without the word "portal". No search with the question's words or meaning finds the
rule: only the address joins the two. This is multi-hop retrieval with entity expansion (as in
IRCoT, Trivedi et al., ACL 2023, without a model in the loop): the lines of the best passages that
are about the question's subject give their identifiers, and each identifier is searched by its
words (BM25) in the same customer's documents in use.

Only identifiers are followed: IP addresses (with their port or prefix), e-mail addresses, and
names with letters and digits joined by "-" or "_" (NTR-WEB01, svc_backup01, INC-4411). A passage
found this way must write the identifier whole. At most `chat_linked_passages` are added, after
the question's own passages; the reranker does not reorder them (it reads the question, which
does not name what joins them).
"""

import re
import uuid
from types import SimpleNamespace

from sqlalchemy.orm import Session

from app.services import lexical, vector_index

SOURCES = 3          # the best passages whose lines are read
MAX_IDENTIFIERS = 4  # identifiers followed per question
PER_IDENTIFIER = 5   # passages read per identifier by the search by words

_IP = r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?:/\d{1,2}|:\d{1,5})?(?![\w.]|\.\d)"
_EMAIL = r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
_NAME = r"(?<![\w-])(?=[\w-]*\d)(?=[\w-]*[A-Za-z])[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)+(?![\w-])"
IDENTIFIER = re.compile(f"{_IP}|{_EMAIL}|{_NAME}")
_MIN_WORD = 4  # question words shorter than this ("il", "che", "the") do not tell a line's subject


def identifiers(text: str) -> list[str]:
    return list(dict.fromkeys(m.group(0) for m in IDENTIFIER.finditer(text or "")))


def _subject_words(question: str) -> set[str]:
    own = set(identifiers(question))
    return {w for w in lexical.words(question) if len(w) >= _MIN_WORD and w not in {o.lower() for o in own}}


def _lines(text: str) -> list[str]:
    """A passage cut into lines (a table or CSV row, a JSON line) and sentences."""
    return [s for line in (text or "").split("\n") for s in re.split(r"(?<=[.!?])\s+", line) if s.strip()]


def subject_identifiers(question: str, passages) -> list[str]:
    """Identifiers of the lines most about the question's subject: the lines of the best passages
    sharing the most question words (at least two, or the only one the question has)."""
    words = _subject_words(question)
    if not words:
        return []
    need = min(2, len(words))
    scored = []
    for p in passages[:SOURCES]:
        for line in _lines(p.text):
            ids = identifiers(line)
            if ids:
                shared = len(words & set(lexical.words(line)))
                if shared >= need:
                    scored.append((shared, ids))
    if not scored:
        return []
    best = max(s for s, _ in scored)
    asked = {i.lower() for i in identifiers(question)}
    found = [i for s, ids in scored if s == best for i in ids if i.lower() not in asked]
    return list(dict.fromkeys(found))[:MAX_IDENTIFIERS]


def _writes(text: str, ident: str) -> bool:
    return re.search(rf"(?<![\w.@-]){re.escape(ident)}(?![\w@-]|\.\d)", text or "", re.I) is not None


def linked(db: Session, question: str, passages, limit: int, in_use) -> list:
    """Passages of the same customers that write an identifier of the question's subject, not
    already among `passages`. `in_use(tenant_id)`: that customer's versions in use."""
    from app.services.retrieval import _passages

    if limit <= 0 or not passages:
        return []
    idents = subject_identifiers(question, passages)
    if not idents:
        return []
    seen = {p.chunk_id for p in passages}
    tenants = list(dict.fromkeys(p.tenant_id for p in passages[:SOURCES]))
    out = []
    for ident in idents:
        for tid in tenants:
            versions = in_use(tid)
            if not versions:
                continue
            hits = vector_index.keyword_search(tid, lexical.query_vector(ident), limit=PER_IDENTIFIER, version_ids=versions)
            points = [SimpleNamespace(payload=h.payload, score=0.0) for h in hits if h.payload and h.payload.get("chunk_id")
                      and uuid.UUID(h.payload["chunk_id"]) not in seen]
            order = [uuid.UUID(pt.payload["chunk_id"]) for pt in points]
            found = {p.chunk_id: p for p in _passages(db, points, active_only=True)}
            for cid in order:
                p = found.get(cid)
                if p is None or p.tenant_id != tid or not _writes(p.text, ident):
                    continue
                p.linked = ident
                seen.add(cid)
                out.append(p)
                if len(out) >= limit:
                    return out
    return out
