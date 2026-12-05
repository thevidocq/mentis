"""0.10.3: what a draft says the documentation does not cover is searched for once more before it is
shown. "Ask the infrastructure on-call to set the share read-only" was in the ransomware procedure;
who the on-call is was in the contacts document, which the first search did not bring: the answer
said "the documentation does not name the infrastructure on-call"."""

import json

from app.services import answer as answer_mod
from app.services import answer_format, answer_progress
from tests.conftest import run_jobs
from tests.test_answer_check import _ask
from tests.test_chat import _analyst, _provider
from tests.test_chat import fake_llm as _fake_llm
from tests.test_indexing import _docx, _tenant, _upload

fake_llm = _fake_llm

GAP = "The documentation does not name the infrastructure on-call."
PROCEDURE = "Ransomware: ask the infrastructure on-call to set the share read-only"
CONTACTS = "Contacts: infrastructure on-call Andrea Lombardi mobile 333 555 0199"


def _reply(sentences):
    return json.dumps({"blocks": [{"type": "paragraph", "sentences": sentences}],
                       "not_found": False, "followups": [], "title": None})


def _customer(sa):
    t = _tenant(sa, "Customer #3")
    _upload(sa, t["id"], "Ransomware.docx", _docx(PROCEDURE))
    _upload(sa, t["id"], "Contacts.docx", _docx(CONTACTS))
    run_jobs(sa)
    return t


def _first_search_misses_contacts(monkeypatch):
    """The first search finds the procedure only, as on the VPS; the gap search finds the contacts."""
    real = answer_mod.retrieval.search_tenants
    queries = []

    def search(db, ids, question, *a, **kw):
        queries.append(question)
        found = real(db, ids, question, *a, **kw)
        return found if question == [GAP] else [p for p in found if "Lombardi" not in p.text]
    monkeypatch.setattr(answer_mod.retrieval, "search_tenants", search)
    return queries


def _drafts(fake_llm, monkeypatch, second):
    replies = [_reply([{"text": "Ask the infrastructure on-call to set the share read-only.", "cite": [1]},
                       {"text": GAP, "missing": True}]), second]
    bodies = []

    def answer_for(body):
        bodies.append(fake_llm.last_user_text(body))
        return replies.pop(0) if replies else second
    monkeypatch.setattr(fake_llm, "answer_for", answer_for)
    return bodies


def test_a_missing_fact_found_elsewhere_is_written_again(super_admin, fake_llm, monkeypatch):
    _provider(super_admin)
    t = _customer(super_admin)
    an = _analyst(super_admin)
    queries = _first_search_misses_contacts(monkeypatch)
    bodies = _drafts(fake_llm, monkeypatch, _reply([
        {"text": "Ask the infrastructure on-call to set the share read-only.", "cite": [1]},
        {"text": "The infrastructure on-call is Andrea Lombardi, mobile 333 555 0199.", "cite": [2]}]))
    _, msg = _ask(an, t["id"], "Who do I call if ransomware hits the file server?")
    assert [GAP] in queries                             # the draft's gap searched as written
    assert len(bodies) == 2                             # written twice: the contacts were new
    assert "Lombardi" not in bodies[0] and "Lombardi" in bodies[1]
    assert "Andrea Lombardi" in msg["content"] and GAP not in msg["content"]
    assert {c["document"] for c in msg["citations"]} == {"Ransomware.docx", "Contacts.docx"}
    assert msg["check"]["issues"] == []


def test_a_gap_nothing_covers_stays(super_admin, fake_llm, monkeypatch):
    _provider(super_admin)
    t = _tenant(super_admin, "Customer #3")
    _upload(super_admin, t["id"], "Ransomware.docx", _docx(PROCEDURE))
    run_jobs(super_admin)
    an = _analyst(super_admin)
    bodies = _drafts(fake_llm, monkeypatch, "unused")
    _, msg = _ask(an, t["id"], "Who do I call if ransomware hits the file server?")
    assert len(bodies) == 1                             # nothing new: no second draft
    assert GAP in msg["content"]


def test_a_draft_without_gaps_is_not_searched_again(super_admin, fake_llm, monkeypatch):
    _provider(super_admin)
    t = _customer(super_admin)
    an = _analyst(super_admin)
    queries = _first_search_misses_contacts(monkeypatch)
    fake_llm.reply_override = _reply([{"text": "Ask the infrastructure on-call to set the share read-only.", "cite": [1]}])
    _ask(an, t["id"], "Who do I call if ransomware hits the file server?")
    assert [GAP] not in queries and len(fake_llm.requests) == 1


def test_missing_sentences_and_the_new_step():
    blocks = answer_format.blocks_of([
        {"type": "heading", "sentences": [{"text": "Contacts"}]},
        {"type": "paragraph", "sentences": [{"text": "A fact.", "cite": [1]}, {"text": GAP, "missing": True}]},
        {"type": "item", "sentences": [{"text": "No phone is given.", "missing": True}]}])
    assert answer_format.missing(blocks) == [GAP, "No phone is given."]
    assert answer_progress.STAGES.index("gaps") == answer_progress.STAGES.index("write") + 1
