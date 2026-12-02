"""Reranker: the second stage of retrieval (services/reranker, retrieval._reranked)."""

import json
import uuid

import httpx
import pytest

from app.core.config import get_settings
from app.services import reranker, retrieval
from tests.conftest import run_jobs
from tests.test_indexing import _db, _tenant, _upload

FAQ = ("# FAQ\n\n" + "".join(f"Q{i}: For server {i} the Responsabile IT del cliente must give the ok.\n\n" for i in range(6)))
CONTACTS = "# Contacts\n\n| Role | Name | Phone |\n|---|---|---|\n| Responsabile IT | Paolo Greco | +39 02 5550 1140 |\n"


@pytest.fixture
def scorer():
    """A fake cross-encoder: a passage that names a person answers "who is" questions."""
    asked = []

    def score(question, texts):
        asked.append(question)
        return [0.95 if "Paolo Greco" in t else 0.05 for t in texts]

    reranker.set_reranker(score)
    yield asked
    reranker.set_reranker(None)


def _setup(super_admin):
    t = _tenant(super_admin, "Nordica")
    _upload(super_admin, t["id"], "faq.md", FAQ.encode())
    _upload(super_admin, t["id"], "contacts.md", CONTACTS.encode())
    run_jobs(super_admin)
    return [uuid.UUID(t["id"])]


def test_reranker_puts_the_answering_passage_first(super_admin, scorer):
    """"Chi è il Responsabile IT?" found the FAQ (same words, no name) before the contacts table."""
    tid = _setup(super_admin)
    hits = retrieval.search_tenants(_db(), tid, "Chi è il Responsabile IT del cliente?", limit=1)
    assert "Paolo Greco" in hits[0].text and hits[0].rerank == 0.95
    assert scorer == ["Chi è il Responsabile IT del cliente?"]


def test_follow_up_is_reranked_with_the_question_before_it(super_admin, scorer):
    tid = _setup(super_admin)
    retrieval.search_tenants(_db(), tid, ["E il suo numero?", "Chi è il Responsabile IT?\nE il suo numero?"], limit=2)
    assert scorer == ["Chi è il Responsabile IT?\nE il suo numero?"]


def test_reranker_off_or_failing_keeps_the_hybrid_order(super_admin, monkeypatch):
    tid = _setup(super_admin)
    reranker.set_reranker(None)
    monkeypatch.setattr(get_settings(), "reranker_url", "")
    plain = retrieval.search_tenants(_db(), tid, "Responsabile IT del cliente", limit=3)
    assert all(p.rerank is None for p in plain)
    # A service that answers 500: the same passages, in the same order, and the answer goes on.
    monkeypatch.setattr(get_settings(), "reranker_url", "http://reranker")
    real_client = httpx.Client
    monkeypatch.setattr(reranker.httpx, "Client",
                        lambda **kw: real_client(transport=httpx.MockTransport(lambda r: httpx.Response(500)), **kw))
    failing = retrieval.search_tenants(_db(), tid, "Responsabile IT del cliente", limit=3)
    assert [p.chunk_id for p in failing] == [p.chunk_id for p in plain]


def test_tei_rerank_answer_is_read_in_the_texts_order(monkeypatch):
    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return httpx.Response(200, json=[{"index": 1, "score": 0.9}, {"index": 0, "score": 0.1}])

    reranker.set_reranker(None)
    monkeypatch.setattr(get_settings(), "reranker_url", "http://reranker")
    real_client = httpx.Client
    monkeypatch.setattr(reranker.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    assert reranker.rerank("q", ["a", "b"]) == [0.1, 0.9]
    assert sent == {"query": "q", "texts": ["a", "b"], "truncate": True, "raw_scores": False}
    # An answer that misses a text is not used.
    monkeypatch.setattr(reranker.httpx, "Client", lambda **kw: real_client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=[{"index": 0, "score": 0.5}])), **kw))
    assert reranker.rerank("q", ["a", "b"]) is None


def test_test_a_question_shows_the_reranker_score(super_admin, scorer):
    t = _tenant(super_admin, "Preview")
    v = _upload(super_admin, t["id"], "contacts.md", CONTACTS.encode())
    run_jobs(super_admin)
    found = super_admin.post(f"/api/tenants/{t['id']}/documents/versions/{v['id']}/search",
                             json={"question": "Chi è il Responsabile IT?"}).json()
    assert found and found[0]["rerank"] == 0.95


def test_embedding_page_reports_the_reranker(super_admin, monkeypatch):
    monkeypatch.setattr(get_settings(), "reranker_url", "")
    assert super_admin.get("/api/platform/embedding").json()["reranker"] == {"enabled": False}
