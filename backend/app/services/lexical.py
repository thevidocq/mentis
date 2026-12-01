"""BM25 keyword vectors: the lexical half of the hybrid search.

The embedding model finds passages by meaning. A command flag (`-PurgeType HardDelete`), a host
(NTR-DC01), an address, a rule or ticket ID, an acronym (RDP) or a role ("Responsabile IT") is
found by its words: that is what BM25 does (Robertson & Zaragoza, "The Probabilistic Relevance
Framework: BM25 and Beyond", 2009), the ranking function of Lucene/Elasticsearch.

Each passage gets a sparse vector: one dimension per word, its weight the BM25 term-frequency part
`tf * (k1 + 1) / (tf + k1 * (1 - b + b * len / avg_len))`. The other part of BM25, the inverse
document frequency (rare words count more, words in every passage count almost nothing), is
computed by Qdrant over the customer's own collection (`Modifier.IDF`), so it follows the
documents as they change. A query vector has weight 1 for each of its words.

Words are lowercase letters and digits. A word joined by "-", ".", "_", "/", ":" or "@"
(NTR-DC01, 10.20.1.10, svc_backup, -PurgeType) counts whole and by its parts, so "dc01" finds
"NTR-DC01" and "NTR-DC01" finds it too. No stemming and no stop-word list: the meaning search
covers word forms, and IDF gives common words their weight. Same model as Qdrant's own BM25
(fastembed "Qdrant/bm25"), without its English stemmer.
"""

import hashlib
import re
from collections import Counter

from qdrant_client import models

NAME = "bm25"          # the sparse vector's name in each customer's collection
K1, B = 1.2, 0.75      # the standard BM25 parameters
AVG_LEN = 256          # the average passage length in words, as in fastembed's BM25

_TOKEN = re.compile(r"[^\W_]+(?:[-_.:/@][^\W_]+)*")


def words(text: str) -> list[str]:
    """The words of a text, joined forms whole and by their parts."""
    out: list[str] = []
    for m in _TOKEN.finditer((text or "").lower()):
        token = m.group(0)
        out.append(token)
        parts = re.findall(r"[^\W_]+", token)
        if len(parts) > 1:
            out += parts
    return out


def _index(word: str) -> int:
    """A stable dimension for a word (the same in every process and release)."""
    return int.from_bytes(hashlib.blake2b(word.encode(), digest_size=4).digest(), "big")


def document_vector(text: str) -> models.SparseVector:
    counts = Counter(words(text))
    length = sum(counts.values())
    norm = K1 * (1 - B + B * length / AVG_LEN)
    weights: dict[int, float] = {}
    for word, tf in counts.items():
        i = _index(word)
        weights[i] = weights.get(i, 0.0) + tf * (K1 + 1) / (tf + norm)
    return models.SparseVector(indices=list(weights), values=list(weights.values()))


def query_vector(text: str) -> models.SparseVector:
    indices = list(dict.fromkeys(_index(w) for w in words(text)))
    return models.SparseVector(indices=indices, values=[1.0] * len(indices))
