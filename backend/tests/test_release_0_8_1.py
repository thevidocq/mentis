"""0.8.1: the search planner reads the catalog of documents and may point a search at one of them
(metadata routing); its searches use the chat's MMR and keep one passage per document."""

import json
import re
import uuid
from types import SimpleNamespace

from app.core.config import get_settings
from app.services import doc_catalog, llm, retrieval, search_plan
from tests.conftest import run_jobs
from tests.test_chat import _analyst, _provider
from tests.test_chat import fake_llm as _fake_llm
from tests.test_indexing import _db, _tenant, _upload
from tests.test_release_0_8_0 import FAQ, INVENTORY

fake_llm = _fake_llm

# Documents that share the planner's words (EDR, Windows) without the answer: the test "noise".
NOISE = [f"# Use case {i}\n\nWindows security event {4600 + i}: the EDR raises an alert on Windows servers when "
         f"process {i} starts. Windows EDR telemetry, Windows server logs, EDR detection rule {i}.\n" for i in range(8)]


def _customer(sa, name="Nordica"):
    t = _tenant(sa, name)
    _upload(sa, t["id"], "inventario_asset.csv", INVENTORY.encode())
    _upload(sa, t["id"], "faq_soc.txt", FAQ.encode())
    for i, text in enumerate(NOISE):
        _upload(sa, t["id"], f"uc_windows_{i}.md", text.encode())
    run_jobs(sa)
    return t


def _p(version, doc="d"):
    return SimpleNamespace(text="t", document_name=doc, heading=None, chunk_id=uuid.uuid4(), version_id=version)


class _Planner:
    def __init__(self, rounds):
        self.rounds, self.calls = list(rounds), []

    def __call__(self, primary, fallback, system, turns):
        self.calls.append(turns[-1].content)
        return llm.LLMReply(json.dumps({"search": self.rounds.pop(0) if self.rounds else []}), 1, 1), primary, 1


# --- The catalog ---------------------------------------------------------------------------------

def test_the_catalog_lists_the_documents_in_use_with_their_headings(super_admin):
    t = _customer(super_admin)
    other = _tenant(super_admin, "Other")
    _upload(super_admin, other["id"], "secret.md", b"# Secret\n\nNot for Nordica.")
    run_jobs(super_admin)
    db = _db()
    cat = doc_catalog.build(db, [uuid.UUID(t["id"])])
    names = [e.name for e in cat]
    assert "faq_soc.txt" in names and "secret.md" not in names  # the chat's customers only
    assert [e.ref for e in cat] == [f"D{i}" for i in range(1, len(cat) + 1)]
    uc = next(e for e in cat if e.name == "uc_windows_0.md")
    assert uc.headings and "Use case 0" in uc.headings[0]
    db.close()


def test_the_planner_reads_the_catalog_and_points_a_search_at_a_document(monkeypatch):
    faq_v, inv_v = uuid.uuid4(), uuid.uuid4()
    catalog = [doc_catalog.Entry("D1", inv_v, "inventario_asset.csv", "Nordica"),
               doc_catalog.Entry("D2", faq_v, "faq_soc.txt", "Nordica", ["Quale EDR usa il cliente?"])]
    planner = _Planner([[{"query": "EDR server Windows", "in": "D2"}, {"query": "EDR"}]])
    monkeypatch.setattr(llm, "call_with_failover", planner)
    asked = []

    def search(query, versions):
        asked.append((query, versions))
        return [_p(faq_v, "faq_soc.txt")] if versions == {faq_v} else []
    plan = search_plan.gather("Che EDR ha NTR-DC01?", "", [_p(inv_v)], {"id": "p"}, search, catalog=catalog)
    assert "CATALOG (data):\nD1 inventario_asset.csv\nD2 faq_soc.txt — Quale EDR usa il cliente?" in planner.calls[0]
    assert asked == [("EDR server Windows", {faq_v}), ("EDR", None)]  # "in": that document only; else all
    assert [p.document_name for p in plan.added] == ["faq_soc.txt"] and plan.documents == ["faq_soc.txt"]


def test_an_unknown_reference_searches_every_document(monkeypatch):
    monkeypatch.setattr(llm, "call_with_failover", _Planner([[{"query": "x", "in": "D99"}]]))
    asked = []
    search_plan.gather("q", "", [_p(uuid.uuid4())], {"id": "p"}, lambda q, v: asked.append(v) or [], catalog=[])
    assert asked == [None]


def test_one_passage_per_document_per_search(monkeypatch):
    a, b, c, d = (uuid.uuid4() for _ in range(4))
    monkeypatch.setattr(llm, "call_with_failover", _Planner([["x"]]))
    found = [_p(a, "A"), _p(a, "A"), _p(a, "A"), _p(b, "B"), _p(c, "C"), _p(d, "D")]
    plan = search_plan.gather("q", "", [_p(uuid.uuid4())], {"id": "p"}, lambda q, v: found)
    assert [p.document_name for p in plan.added] == ["A", "B", "C"]  # the best of each, up to PER_QUERY


def test_a_search_can_be_limited_to_one_document(super_admin):
    t = _customer(super_admin)
    db = _db()
    faq = next(e for e in doc_catalog.build(db, [uuid.UUID(t["id"])]) if e.name == "faq_soc.txt")
    found = retrieval.search_tenants(db, [uuid.UUID(t["id"])], ["EDR Windows"], limit=5, rerank=False,
                                     version_ids={faq.version_id})
    assert found and {p.document_name for p in found} == {"faq_soc.txt"}
    db.close()


# --- In the chat, with documents that share the words -------------------------------------------------

def test_the_faq_is_found_among_documents_that_share_its_words(super_admin, fake_llm, monkeypatch):
    monkeypatch.setattr(get_settings(), "chat_passages", 1)
    _provider(super_admin)
    t = _customer(super_admin)

    def plan_for(user):  # points at the FAQ, by the reference the catalog gives it
        ref = re.search(r"^(D\d+) faq_soc\.txt", user, re.M)
        return [] if "Microsoft Defender" in user.split("CATALOG (data):")[0] else [{"query": "EDR server Windows", "in": ref.group(1)}]
    fake_llm.plan_for = plan_for
    an = _analyst(super_admin)
    an.post("/api/chats", json={"tenant_id": t["id"], "message": "Che EDR ha NTR-DC01?"})
    sent = fake_llm.requests[-1]["body"]["messages"][-1]["content"]
    assert "Microsoft Defender for Endpoint" in sent
    logs = super_admin.get("/api/logs?action=chat.search_planned").json()
    ev = (logs["items"] if isinstance(logs, dict) else logs)[0]["detail"]
    assert ev["documents"] == ["faq_soc.txt"] and ev["catalog"] == 10
    assert "EDR" not in json.dumps(ev)  # document names, never the searches
