"""Reranker: a cross-encoder that reads each candidate passage together with the question.

The hybrid search (services/retrieval: meaning + BM25) compares fingerprints computed in advance:
fast, but it never reads a passage with the question. "Chi è il Responsabile IT del cliente?"
then prefers "serve l'ok del Responsabile IT del cliente" (same words, no name) to the contacts
table that answers it. A cross-encoder scores each (question, passage) pair jointly and puts the
passage that answers first (Nogueira & Cho 2019, "Passage Re-ranking with BERT"; the standard
second stage of retrieval systems).

It runs in its own Text Embeddings Inference container (`reranker` in docker-compose, model
BAAI/bge-reranker-v2-m3, multilingual) through its `/rerank` endpoint. Optional: with no URL, or
when the service fails or is too slow, the hybrid order is used and the answer goes on.
"""

import logging
import math
from collections.abc import Callable

import httpx

from app.core.config import get_settings

_log = logging.getLogger("mentis.reranker")

Reranker = Callable[[str, list[str]], list[float]]
_override: Reranker | None = None
MAX_RESPONSE = 1_000_000


def set_reranker(fn: Reranker | None) -> None:
    """Tests: a function (question, texts) -> scores in place of the service."""
    global _override
    _override = fn


def enabled() -> bool:
    return _override is not None or bool(get_settings().reranker_url.strip())


def rerank(question: str, texts: list[str]) -> list[float] | None:
    """A score in [0, 1] for each text, in the texts' order; None when the reranker is off or
    failed (logged: the caller keeps its own order)."""
    if not texts or not enabled():
        return None
    if _override is not None:
        return list(_override(question, texts))
    s = get_settings()
    try:
        with httpx.Client(timeout=s.reranker_timeout_seconds) as client:
            r = client.post(f"{s.reranker_url.rstrip('/')}/rerank",
                            json={"query": question, "texts": texts, "truncate": True, "raw_scores": False})
        if r.status_code != 200 or len(r.content) > MAX_RESPONSE:
            _log.warning("reranker answered %s: the hybrid order is used", r.status_code)
            return None
        scores = [None] * len(texts)
        for item in r.json():
            i, score = int(item["index"]), float(item["score"])
            if 0 <= i < len(texts) and math.isfinite(score):
                scores[i] = score
        if any(v is None for v in scores):
            _log.warning("reranker returned an incomplete answer: the hybrid order is used")
            return None
        return scores
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
        _log.warning("reranker not usable (%s): the hybrid order is used", e.__class__.__name__)
        return None


def info(candidates: int | None = None) -> dict:
    """For the Embedding page: whether the reranker is on, its model and whether it answers.
    `candidates`: the platform value (services/search_settings); the environment's if not given."""
    s = get_settings()
    candidates = candidates or s.reranker_candidates
    url = s.reranker_url.strip()
    if not url:
        return {"enabled": False}
    try:
        with httpx.Client(timeout=5) as client:
            r = client.get(f"{url.rstrip('/')}/info")
        model = r.json().get("model_id") if r.status_code == 200 else None
        return {"enabled": True, "reachable": r.status_code == 200, "model": model,
                "candidates": candidates}
    except (httpx.HTTPError, ValueError):
        return {"enabled": True, "reachable": False, "model": None, "candidates": candidates}
