"""0.10.4: the gap search takes a second round when the draft written again names a new gap
(VLX-FS01: the second draft said who approves isolating a Tier 2 server is not documented), never
searches a gap twice, and does not run when Search planning is "off"."""

from app.services import answer as answer_mod
from tests.conftest import run_jobs
from tests.test_answer_check import _ask
from tests.test_chat import _analyst, _provider
from tests.test_chat import fake_llm as _fake_llm
from tests.test_indexing import _docx, _tenant, _upload
from tests.test_release_0_10_3 import CONTACTS, GAP, PROCEDURE, _reply

fake_llm = _fake_llm

MATRIX = "Approvals: isolate a Tier 2 server, the owner team manager approves"
GAP2 = "The documentation does not say who approves isolating a Tier 2 server."
STEP = {"text": "Ask the infrastructure on-call to set the share read-only.", "cite": [1]}
ONCALL = {"text": "The infrastructure on-call is Andrea Lombardi, mobile 333 555 0199.", "cite": [2]}


def _customer(sa):
    t = _tenant(sa, "Customer #3")
    _upload(sa, t["id"], "Ransomware.docx", _docx(PROCEDURE))
    _upload(sa, t["id"], "Contacts.docx", _docx(CONTACTS))
    _upload(sa, t["id"], "Matrix.docx", _docx(MATRIX))
    run_jobs(sa)
    return t


def _first_search_finds_the_procedure_only(monkeypatch):
    real = answer_mod.retrieval.search_tenants
    queries = []

    def search(db, ids, question, *a, **kw):
        queries.append(question)
        found = real(db, ids, question, *a, **kw)
        if question == [GAP]:
            return [p for p in found if "Lombardi" in p.text]
        if question == [GAP2]:
            return [p for p in found if "Tier 2" in p.text]
        return [p for p in found if "Lombardi" not in p.text and "Tier 2" not in p.text]
    monkeypatch.setattr(answer_mod.retrieval, "search_tenants", search)
    return queries


def _drafts(fake_llm, monkeypatch, replies):
    bodies = []

    def answer_for(body):
        bodies.append(fake_llm.last_user_text(body))
        return replies.pop(0) if len(replies) > 1 else replies[0]
    monkeypatch.setattr(fake_llm, "answer_for", answer_for)
    return bodies


def test_a_new_gap_in_the_second_draft_is_searched_in_a_second_round(super_admin, fake_llm, monkeypatch):
    _provider(super_admin)
    t = _customer(super_admin)
    an = _analyst(super_admin)
    queries = _first_search_finds_the_procedure_only(monkeypatch)
    bodies = _drafts(fake_llm, monkeypatch, [
        _reply([STEP, {"text": GAP, "missing": True}]),
        _reply([STEP, ONCALL, {"text": GAP2, "missing": True}]),
        _reply([STEP, ONCALL, {"text": "Isolating a Tier 2 server needs the owner team manager.", "cite": [3]}])])
    _, msg = _ask(an, t["id"], "Who do I call if ransomware hits the file server?")
    assert len(bodies) == 3 and [GAP] in queries and [GAP2] in queries
    assert "Tier 2" in bodies[2] and GAP2 not in msg["content"] and "Lombardi" in msg["content"]


def test_a_gap_is_never_searched_twice_and_two_rounds_at_most(super_admin, fake_llm, monkeypatch):
    _provider(super_admin)
    t = _customer(super_admin)
    an = _analyst(super_admin)
    queries = _first_search_finds_the_procedure_only(monkeypatch)
    # Every draft repeats the first gap (in other case) and names the second one.
    same = _reply([STEP, {"text": GAP.upper(), "missing": True}, {"text": GAP2, "missing": True}])
    bodies = _drafts(fake_llm, monkeypatch, [_reply([STEP, {"text": GAP, "missing": True}]), same])
    _ask(an, t["id"], "Who do I call if ransomware hits the file server?")
    assert queries.count([GAP]) == 1 and queries.count([GAP.upper()]) == 0
    assert queries.count([GAP2]) == 1
    assert len(bodies) == 3  # first draft + one per round with new passages


def test_search_planning_off_runs_no_gap_search(super_admin, fake_llm, monkeypatch):
    _provider(super_admin)
    t = _customer(super_admin)
    an = _analyst(super_admin)
    queries = _first_search_finds_the_procedure_only(monkeypatch)
    monkeypatch.setattr(answer_mod.search_settings, "planner_mode", lambda db, tset: "off")
    bodies = _drafts(fake_llm, monkeypatch, [_reply([STEP, {"text": GAP, "missing": True}])])
    _, msg = _ask(an, t["id"], "Who do I call if ransomware hits the file server?")
    assert [GAP] not in queries and len(bodies) == 1 and GAP in msg["content"]


def test_rounds_and_gap_keys():
    assert answer_mod.GAP_ROUNDS == 2
    assert answer_mod._gap_key("  The  Documentation\n does NOT ") == answer_mod._gap_key("the documentation does not")
