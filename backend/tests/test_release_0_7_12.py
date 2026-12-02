"""0.7.12, from the assessment of 0.7.11.

- The time under an answer was the model's alone (4.5 s) while the User waited about 60 s.
- A chat on the General Knowledge Base began "The customer's documentation does not cover this".
- "Marco Ferri è il Service Manager, vero?": right answer, but uncited sentences and advice no
  document gives ("ask the customer").
"""

import time

from app.services import prompts
from tests.conftest import run_jobs
from tests.test_answer_check import _ask
from tests.test_chat import _analyst, _provider
from tests.test_chat import fake_llm as _fake_llm
from tests.test_indexing import _docx, _tenant, _upload

fake_llm = _fake_llm


def test_the_answer_time_is_the_time_waited(super_admin, fake_llm, monkeypatch):
    from app.services import retrieval

    _provider(super_admin)
    t = _tenant(super_admin, "Customer #2")
    _upload(super_admin, t["id"], "Escalation.docx", _docx("Escalate brute force attacks to Mario Rossi phone 111"))
    run_jobs(super_admin)
    real = retrieval.search_tenants

    def slow(*a, **k):  # a slow search (the reranker on a small CPU)
        time.sleep(0.3)
        return real(*a, **k)

    monkeypatch.setattr(retrieval, "search_tenants", slow)
    an = _analyst(super_admin)
    ex, msg = _ask(an, t["id"], "Who handles brute force?")
    assert ex["answer"]["latency_ms"] >= 300 and msg["latency_ms"] >= 300


def test_no_customer_line_on_the_general_knowledge_base():
    rule = prompts.SYSTEM_RULES
    assert "when the CUSTOMER SCOPE is the General Knowledge Base itself, there is no customer: write no such line" in rule


def test_a_wrong_premise_is_answered_with_a_citation_and_no_advice():
    rule = prompts.SYSTEM_RULES
    assert "12. When the question takes for granted something the passages contradict" in rule
    assert "Never add advice, checks or next steps that no passage gives" in rule
