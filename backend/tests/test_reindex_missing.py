"""A reindex that cannot index some versions (2 Dec: uc_syslog.json, waiting for approval, timed out
on a saturated embedding service and paused the chat of every customer for hours)."""

import uuid

import httpx
import pytest

from app.services import embeddings, indexing
from tests.conftest import run_jobs
from tests.test_indexing import _ask, _docx, _tenant, _upload


def _fail_for(monkeypatch, names: set[str]):
    """index_version fails for the versions whose file name is in `names`."""
    real = indexing.index_version

    def flaky(db, v, cfg, **kw):
        if v.original_filename in names:
            raise embeddings.EmbeddingError("Embedding service not reachable at http://embeddings/v1: ReadTimeout")
        return real(db, v, cfg, **kw)

    monkeypatch.setattr(indexing, "index_version", flaky)


def _ready_chat(db_tenant_ids):
    """Answers are possible (no pause) when check_ready does not raise."""
    from app.core.db import get_db
    db = next(get_db())
    indexing.check_ready(db, embeddings.get_config(db))


def test_version_not_in_use_failing_does_not_pause_answers(super_admin, monkeypatch):
    t = _tenant(super_admin, "Alfa")
    _upload(super_admin, t["id"], "Live.docx", _docx("Phishing procedure in use"))
    run_jobs(super_admin)
    # A General Knowledge Base version always waits for approval: ready, not in use.
    general = next(x["id"] for x in super_admin.get("/api/tenants").json() if x["is_global"])
    _upload(super_admin, general, "Waiting.docx", _docx("A procedure waiting for approval"))
    run_jobs(super_admin)
    _fail_for(monkeypatch, {"Waiting.docx"})
    assert super_admin.post("/api/platform/embedding/reindex").status_code == 202
    run_jobs(super_admin)
    state = super_admin.get("/api/platform/embedding").json()["reindex"]
    assert state["status"] == "done" and not state["blocking"]
    assert [m["name"] for m in state["missing"]] == ["Waiting.docx v1"] and state["missing"][0]["in_use"] is False
    _ready_chat([t["id"]])  # answers go on
    assert _ask([t["id"]], "phishing procedure")


def test_version_in_use_failing_pauses_until_indexed_again(super_admin, monkeypatch):
    t = _tenant(super_admin, "Beta")
    _upload(super_admin, t["id"], "A.docx", _docx("Alpha procedure about ransomware"))
    _upload(super_admin, t["id"], "B.docx", _docx("Beta procedure about phishing"))
    run_jobs(super_admin)
    _fail_for(monkeypatch, {"B.docx"})
    super_admin.post("/api/platform/embedding/reindex")
    run_jobs(super_admin)
    state = super_admin.get("/api/platform/embedding").json()["reindex"]
    assert state["status"] == "done" and state["blocking"] is True and state["missing"][0]["in_use"] is True
    with pytest.raises(embeddings.EmbeddingModelChanged):
        _ready_chat([t["id"]])
    # Only the missing one is indexed again: the rest of the index is not cleared.
    monkeypatch.undo()
    assert super_admin.post("/api/platform/embedding/reindex?missing=true").status_code == 202
    run_jobs(super_admin)
    state = super_admin.get("/api/platform/embedding").json()["reindex"]
    assert state["status"] == "done" and not state["blocking"] and not state.get("missing")
    _ready_chat([t["id"]])
    texts = " ".join(p.text for p in _ask([t["id"]], "procedure"))
    assert "ransomware" in texts and "phishing" in texts
    # Nothing missing any more: the button has nothing to do.
    assert super_admin.post("/api/platform/embedding/reindex?missing=true").status_code == 409


def test_embedding_batch_that_times_out_is_split(monkeypatch):
    """A saturated CPU: a batch of 4 times out every time, single texts pass."""
    from app.services import retry

    monkeypatch.setattr(retry, "DELAYS", (0, 0))
    monkeypatch.setattr(embeddings, "_override", None)
    sizes = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json
        texts = json.loads(request.content)["input"]
        sizes.append(len(texts))
        if len(texts) > 1:
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [float(len(texts[0])), 1.0]}]})

    real_client = httpx.Client
    monkeypatch.setattr(embeddings.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    cfg = {"url": "http://embeddings/v1", "model": "m", "api_key": None}
    out = embeddings.embed(cfg, ["a", "bb", "ccc", "dddd"], retry=True, background=False)
    assert [v[0] for v in out] == [1.0, 2.0, 3.0, 4.0]  # order kept
    assert 1 in sizes and max(sizes) > 1
    # Without retry (a chat question) nothing is split: the error comes back at once.
    with pytest.raises(embeddings.EmbeddingError):
        embeddings.embed(cfg, ["a", "bb"], retry=False)


def test_missing_only_needs_a_list(super_admin):
    assert super_admin.post("/api/platform/embedding/reindex?missing=true").status_code == 409
    assert uuid  # keep import
