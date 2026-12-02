"""0.7.10, from the 50-question benchmark on 0.7.9: a name written elsewhere in the customer's
documentation, the answer's language, the question that needs two documents."""

import json
import uuid
from types import SimpleNamespace

import pytest

from app.core.config import get_settings
from app.services import answer_check, language, linking, prompts, retrieval
from tests.conftest import run_jobs
from tests.test_answer_check import _ask, _mode
from tests.test_chat import _analyst, _provider
from tests.test_chat import fake_llm as _fake_llm
from tests.test_indexing import _db, _docx, _tenant, _upload

fake_llm = _fake_llm


def _blocks(*sentences, cite=(1,)):
    return json.dumps({"blocks": [{"type": "paragraph", "sentences": [{"text": s, "cite": list(cite)} for s in sentences]}],
                       "not_found": False, "followups": [], "title": None})


# --- A name the cited passage lacks, but the customer's documentation writes -----------------

def _customer(sa):
    t = _tenant(sa, "Customer #2")
    _upload(sa, t["id"], "Escalation.docx", _docx("Escalate brute force attacks to Mario Rossi phone 111"))
    _upload(sa, t["id"], "About.docx", _docx("Customer profile: Nordica Trasporti is a logistics company with 40 depots"))
    run_jobs(sa)
    return t


def test_a_documented_name_is_settled_by_level_2(super_admin, fake_llm):
    """E01: "...the firewall of Nordica Trasporti [8][11][12]" was flagged "Name not in the sources",
    though the company name is in the customer's documents. Level 2 accepted the statement."""
    _provider(super_admin)
    t = _customer(super_admin)
    an = _analyst(super_admin)
    fake_llm.reply_override = _blocks("For Nordica Trasporti escalate brute force attacks to Mario Rossi, phone 111.")
    ex, msg = _ask(an, t["id"])
    first = ex["answer"]["check"]
    # While level 2 reads, a soft issue is not shown; level 2 accepted the statement: no issue.
    assert first["level2"] == "pending" and first["issues"] == []
    assert msg["check"]["level2"] == "ok" and msg["check"]["issues"] == [], msg["check"]
    # Level 2 rejects it: the issue stays, marked as a documented name.
    fake_llm.unsupported = [1]
    _, msg = _ask(an, t["id"])
    names = [i for i in msg["check"]["issues"] if i.get("value_kind") == "name"]
    assert names and names[0]["text"] == "Nordica Trasporti" and names[0]["documented"] and names[0]["level"] == [1, 2]


def test_an_invented_name_stays_a_hard_issue(super_admin, fake_llm):
    _provider(super_admin)
    t = _customer(super_admin)
    an = _analyst(super_admin)
    fake_llm.reply_override = _blocks("Escalate brute force attacks to Giorgio Neri, phone 111.")
    ex, msg = _ask(an, t["id"])
    assert [i["text"] for i in ex["answer"]["check"]["issues"]] == ["Giorgio Neri"]  # shown at once: not soft
    assert [(i["text"], i.get("documented")) for i in msg["check"]["issues"]] == [("Giorgio Neri", None)]


def test_a_name_of_another_customer_is_not_documented(super_admin, fake_llm):
    """Only the chat's customers' documents count: another customer's contact stays invented here."""
    _provider(super_admin)
    t = _customer(super_admin)
    other = _tenant(super_admin, "Customer #9")
    _upload(super_admin, other["id"], "Contacts.docx", _docx("Service Manager: Elena Russo"))
    run_jobs(super_admin)
    an = _analyst(super_admin)
    fake_llm.reply_override = _blocks("Escalate brute force attacks to Elena Russo, phone 111.")
    ex, _ = _ask(an, t["id"])
    assert [(i["text"], i.get("soft")) for i in ex["answer"]["check"]["issues"]] == [("Elena Russo", None)]


# --- The answer's language -----------------------------------------------------------------

@pytest.mark.parametrize("question,expected", [
    ("Posso isolare NTR-FS01 dall'EDR senza chiedere?", "it"),
    ("Canale di notifica per una P2?", "it"),
    ("Quanto dura una sessione VPN?", "it"),
    ("Who is the IT manager of the customer?", "en"),
    ("What is the jump host IP?", "en"),
])
def test_the_question_language_is_identified(question, expected):
    assert language.of_question(question) == expected


def test_a_short_question_takes_the_chat_language():
    """I05 and others: "Che EDR ha NTR-DC01?" (identifiers removed: three words) was answered in English."""
    assert language.of_question("Che EDR ha NTR-DC01?") is None
    assert language.of_question("Che EDR ha NTR-DC01?", ["Chi è il CISO del cliente?", "Quali host gestisce Paolo Greco?"]) == "it"
    assert language.of_question("NTR-DC01?") is None  # no words of its own


def test_identifiers_do_not_count_as_words():
    assert language.plain("Isola `NTR-FS01` (10.20.1.12) via EDR, poi C:\\Temp e svc_backup") == "Isola via , poi e"


def test_the_model_is_told_the_language():
    msg = prompts.user_message("Che EDR ha NTR-DC01?", [], "Customer #2", "Italian")
    assert msg.endswith("QUESTION: Che EDR ha NTR-DC01?\nANSWER LANGUAGE: Italian")
    assert "ANSWER LANGUAGE" not in prompts.user_message("x", [], "Customer #2")
    assert "ANSWER LANGUAGE given after the question" in prompts.SYSTEM_RULES


def test_an_answer_in_another_language_is_an_issue():
    english = ("NTR-FS01 is listed as a file server in the asset inventory, and the documentation says that "
               "isolating a server always requires the approval of the customer's IT manager [1].")
    issues = answer_check.language(english, "it")
    assert issues == [{"level": [1], "kind": "language", "text": "", "expected": "Italian", "found": "English"}]
    italian = ("NTR-FS01 è un file server nell'inventario, e la documentazione dice che l'isolamento di un server "
               "richiede sempre l'autorizzazione del responsabile IT del cliente [1].")
    assert answer_check.language(italian, "it") == []
    assert answer_check.language(english, None) == []                 # question language unknown: nothing to compare
    assert answer_check.language("Yes, call the CISO [1].", "it") == []  # too short to tell
    # Table rows and code are often copied from English documents: only the prose counts.
    table = ("Gli host di Paolo Greco sono elencati nell'inventario del cliente con il loro ruolo [1]:\n\n"
             "| hostname | role | operating system |\n|---|---|---|\n| NTR-DC01 | Domain Controller of the main site | Windows Server 2022 |\n"
             "| NTR-DC02 | Domain Controller of the disaster recovery site | Windows Server 2022 |")
    assert answer_check.language(table, "it") == []


def test_the_language_issue_reaches_the_chat_and_the_rewrite(super_admin, fake_llm):
    _provider(super_admin)
    t = _customer(super_admin)
    an = _analyst(super_admin)
    fake_llm.reply_override = _blocks("Brute force attacks are escalated to Mario Rossi, who can be reached on phone 111 at any time.")
    q = "Chi devo chiamare per un attacco brute force?"
    _, msg = _ask(an, t["id"], q)
    answers = [r["body"]["messages"][-1]["content"] for r in fake_llm.requests if r not in fake_llm.check_requests]
    assert answers[-1].endswith("ANSWER LANGUAGE: Italian")
    assert [i["kind"] for i in msg["check"]["issues"]] == ["language"]
    assert msg["check"]["issues"][0]["expected"] == "Italian"
    # Hide mode: written again, told which language.
    _mode(super_admin, t["id"], "hide")
    _ask(an, t["id"], q)
    asked = [r["body"]["messages"][-1]["content"] for r in fake_llm.requests if r not in fake_llm.check_requests]
    assert "written in English: write it in Italian" in asked[-1]
    # The note sent back with the history ignores the language (it is not about facts).
    assert answer_check.history_note({"level2": "ok", "issues": [{"kind": "language", "text": "", "level": [1]}]}) == ""


# --- The question that needs two documents (I12) ---------------------------------------------

INVENTORY = ("hostname,ip,ruolo,sistema,criticita,owner\n"
             "NTR-DC01,10.20.1.10,Domain Controller,Windows Server 2022,Alta,Paolo Greco\n"
             "NTR-FS01,10.20.1.12,File server,Windows Server 2019,Alta,Paolo Greco\n"
             "NTR-WEB01,172.16.30.5,Portale clienti,Ubuntu 22.04,Media,Team Web\n"
             "NTR-VPN01,172.16.30.9,Gateway VPN,FortiGate,Alta,Paolo Greco\n")
FIREWALL = json.dumps({"firewall": "NTR-FW-EDGE", "rules": [
    {"id": 101, "name": "web-in", "source": "any", "destination": "172.16.30.5", "port": 443, "action": "allow"},
    {"id": 102, "name": "vpn-in", "source": "any", "destination": "172.16.30.9", "port": 10443, "action": "allow"},
    {"id": 110, "name": "deny-rdp", "source": "any", "destination": "10.20.1.0/24", "port": 3389, "action": "deny"}]}, indent=2)


def _p(text, tid=None):
    return SimpleNamespace(text=text, tenant_id=tid or uuid.uuid4(), chunk_id=uuid.uuid4())


def test_identifiers_of_the_question_subject():
    q = "Il portale clienti è raggiungibile da internet e su che porta?"
    assert linking.subject_identifiers(q, [_p(INVENTORY)]) == ["NTR-WEB01", "172.16.30.5"]
    # Lines about something else give nothing; an identifier the question names is searched already.
    assert linking.subject_identifiers("Chi è il CISO?", [_p(INVENTORY)]) == []
    assert "NTR-WEB01" not in linking.subject_identifiers("Il portale clienti NTR-WEB01 ha una regola?", [_p(INVENTORY)])
    assert linking.identifiers("mail soc@x.example, host svc_backup01, 10.0.0.1:8080, P1, 2023-2024, T1059") == \
        ["soc@x.example", "svc_backup01", "10.0.0.1:8080"]


def test_the_firewall_rule_of_the_portal_is_found(super_admin, monkeypatch):
    t = _tenant(super_admin, "Nordica")
    _upload(super_admin, t["id"], "inventario_asset.csv", INVENTORY.encode())
    _upload(super_admin, t["id"], "regole_firewall.json", FIREWALL.encode())
    for i in range(8):  # other documents, so the rule is not found by the question's own words
        _upload(super_admin, t["id"], f"note_{i}.md", f"# Shift {i}\n\nShift {i} covers night on-call duty and the review of open tickets.\n".encode())
    run_jobs(super_admin)
    q = "Il portale clienti è raggiungibile da internet e su che porta?"
    tid = uuid.UUID(t["id"])
    monkeypatch.setattr(get_settings(), "chat_linked_passages", 0)
    alone = retrieval.search_tenants(_db(), [tid], q, limit=3)
    assert any("Portale clienti" in p.text for p in alone)
    if any("web-in" in p.text for p in alone):
        pytest.skip("the search found the rule by itself")
    monkeypatch.setattr(get_settings(), "chat_linked_passages", 2)
    found = retrieval.search_tenants(_db(), [tid], q, limit=3)
    rule = [p for p in found if "web-in" in p.text]
    assert rule and rule[0].linked in ("172.16.30.5", "NTR-WEB01")
    assert len({p.chunk_id for p in found}) == len(found)


def test_linked_passages_stay_in_the_customer(super_admin):
    """The identifier is searched only in the customers of the search, never in another one."""
    a, b = _tenant(super_admin, "Alfa"), _tenant(super_admin, "Beta")
    _upload(super_admin, a["id"], "inventario_asset.csv", INVENTORY.encode())
    _upload(super_admin, b["id"], "regole_firewall.json", FIREWALL.encode())
    run_jobs(super_admin)
    found = retrieval.search_tenants(_db(), [uuid.UUID(a["id"])], "Il portale clienti è raggiungibile da internet e su che porta?", limit=3)
    assert found and all(str(p.tenant_id) == a["id"] for p in found)
