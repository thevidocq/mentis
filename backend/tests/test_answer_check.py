"""Answer check: level 1 (values, no model) and level 2 (a model checks each statement)."""

import json

import pytest
from app.services import answer_check
from app.services.answer_check import merge, units, values

from tests.test_chat import _analyst, _provider, _setup
from tests.test_chat import fake_llm as _fake_llm

fake_llm = _fake_llm

SRC = ("Brute force attacks: call the SOC on-call Mario Rossi, phone +39 085 111 2233. If he does not answer within "
       "15 minutes, call Laura Bianchi, phone +39 085 444 5566. Critical incidents within 30 minutes; high within 2 hours. "
       "Mail soc@acme.example, ticket INC-123456, window 10:30, 99.9% uptime.")


# --- Level 1, pure --------------------------------------------------------------------

@pytest.mark.parametrize("answer", [
    "Chiama **Mario Rossi**, +39 085 1112233 [1], poi Laura entro **15 minuti** [1].",
    "Call 085 111 2233 [1]. High severity within 120 min [1]; critical within 0.5 ore [1].",
    "Write to SOC@ACME.EXAMPLE about INC-123456 at 10:30 [1]; uptime 99,9 % [1].",
])
def test_values_that_match_in_any_wording(answer):
    assert values.check(answer, {1: SRC}, [SRC]) == []


def test_values_that_do_not_match():
    issues = values.check("Critici entro **60 minuti** [1]. Backup: +39 085 444 5656 [1]. Ticket INC-999999 [1].", {1: SRC}, [SRC])
    by_text = {i["text"]: i for i in issues}
    assert set(by_text) == {"60 minuti", "+39 085 444 5656", "INC-999999"}
    assert "expected" not in by_text["60 minuti"]                          # 15 or 30 minutes: ambiguous
    assert by_text["+39 085 444 5656"]["expected"] == "+39 085 444 5566"  # clearly the closest
    assert all(i["level"] == [1] and i["kind"] == "value" for i in issues)


def test_units_and_merge():
    us = units.split("Per **Acme**:\n\n1. Chiama Mario, +39 085 444 5656 [1].\n2. Poi Laura [1]. Apri un ticket [2].")
    assert [(u.plain, u.cites) for u in us] == [("Per Acme", []), ("Chiama Mario, +39 085 444 5656", [1]),
                                               ("Poi Laura", [1]), ("Apri un ticket", [2])]
    l1 = [{"level": [1], "kind": "value", "text": "+39 085 444 5656", "statement": us[1].text}]
    l2 = [{"level": [2], "kind": "statement", "text": u.raw, "statement": u.text} for u in (us[1], us[3])]
    merged = merge(l1, l2)
    assert merged[0]["level"] == [1, 2] and [m["text"] for m in merged[1:]] == ["Apri un ticket"]
    # A value flagged in one statement never swallows the rejection of another (same value inside).
    l1 = [{"level": [1], "kind": "value", "text": "5 minutes", "statement": "Notify within 5 minutes"}]
    l2 = [{"level": [2], "kind": "statement", "text": "Isolate within 15 minutes", "statement": "Isolate within 15 minutes"}]
    assert [m["level"] for m in merge(l1, l2)] == [[1], [2]]


def test_list_items_take_the_citation_of_their_heading():
    text = ("1. **Triage (rule 'Apache 2.4.49 flaw CVE-2021-41773')**\n"
            "   1. Check source IP, target, HTTP method and timestamp in CommonSecurityLog [1].\n"
            "2. **If it is a true positive** [2]\n"
            "   - Immediately: isolate the entity, block the anomalous access, revoke tokens and sessions.\n"
            "   - Within 30 minutes: export 72 hours of CommonSecurityLog before the alert.\n")
    us = units.split(text)
    by = {u.plain[:20]: u for u in us}
    assert by["Triage (rule 'Apache"].intro and not by["Triage (rule 'Apache"].cites
    assert by["Immediately: isolate"].cites == [2] and by["Immediately: isolate"].inherited
    assert by["Within 30 minutes: e"].cites == [2]
    assert answer_check.level1(text, [{"n": 1}, {"n": 2}], {1: "Rule Apache 2.4.49 flaw CVE-2021-41773: check the log", 2: "Immediately isolate the entity, block the anomalous access, revoke tokens and sessions; within 30 minutes export 72 hours of logs"}) == []
    # An item that borrows the citation of its heading but whose words are not in that passage is an
    # order of its own: flagged as uncited.
    assert [i["kind"] for i in answer_check.level1(text, [{"n": 1}, {"n": 2}], {1: "Rule Apache 2.4.49 flaw CVE-2021-41773: check the log", 2: "Isolate the entity; within 30 minutes export 72 hours of logs"})] == ["uncited"]
    # The heading's values are checked against the passages of its items: an invented one is caught.
    bad = text.replace("CVE-2021-41773", "CVE-2099-00001")
    assert [(i["kind"], i["text"]) for i in answer_check.level1(bad, [{"n": 1}, {"n": 2}], {1: "Rule Apache 2.4.49 flaw CVE-2021-41773", 2: "Immediately isolate the entity, block the anomalous access, revoke tokens and sessions; within 30 minutes export 72 hours of logs"})] \
        == [("value", "CVE-2099-00001")]


def test_uncited_heading_values_and_lead_lines_are_still_checked():
    passages = {1: "Email soc@acme.com for escalation."}
    for text in ("- Call the CEO at +39 333 9999888 now\n  - Email soc@acme.com [1]",
                 "**Call +39 333 9999888**\n- Email soc@acme.com [1]",
                 "Call +39 333 9999888 first:\n- Email soc@acme.com [1]"):
        assert [i["text"] for i in answer_check.level1(text, [{"n": 1}], passages)] == ["+39 333 9999888"], text
    # Lead lines and headings go to level 2, marked, with the passages of their items.
    us = units.split("Never contact the CISO, wait for the customer [1]:\n- Email soc@acme.com")
    assert us[0].intro and us[0].cites == [1]
    from app.services.answer_check import judge
    assert judge.TOTAL_SECONDS > 0 and not hasattr(judge, "INTRO_WORDS")


def test_sentences_on_the_same_line_do_not_inherit():
    us = units.split("Escalate to Mario Rossi [1]. Then isolate the host immediately and reset every password.")
    assert [u.cites for u in us] == [[1], []]


def test_cut_answer_is_recognised():
    from app.services.answer import _parse_json
    data = _parse_json('{"answer": "Step one [1]. Step two and then ve')
    assert data == {"answer": "Step one [1]. Step two and then ve", "_cut": True}
    assert "_cut" not in _parse_json('{"answer": "ok [1]", "not_found": false}')


# --- In the chat -----------------------------------------------------------------------

def _answer(text, cite=True):
    return json.dumps({"answer": text, "not_found": False, "followups": [], "title": "T"})


def _ask(an, tenant_id, q="Who handles brute force escalation?"):
    r = an.post("/api/chats", json={"tenant_id": tenant_id, "message": q})
    assert r.status_code == 201, r.text
    chat = an.get(f"/api/chats/{r.json()['chat']['id']}").json()  # after the background check
    return r.json(), chat["messages"][-1]


def _mode(sa, tenant_id, mode, checker=None):
    r = sa.put(f"/api/tenants/{tenant_id}/llm", json={"answer_check": mode, "checker_id": checker})
    assert r.status_code == 200, r.text


def test_warn_mode_shows_the_answer_then_adds_the_check(super_admin, fake_llm):
    _provider(super_admin)
    alfa, _ = _setup(super_admin)
    an = _analyst(super_admin)
    ex, msg = _ask(an, alfa["id"])
    assert ex["answer"]["check"]["level2"] == "pending" and ex["answer"]["check"]["issues"] == []
    assert msg["check"]["level2"] == "ok" and msg["check"]["issues"] == []
    assert msg["check"]["checker"] == {"name": "Claude", "model": "claude-haiku-5-5"}  # no checker: the answering model
    req = fake_llm.check_requests[-1]["body"]
    assert "MENTIS ANSWER CHECK" in req["system"] and "Mario Rossi" in req["messages"][0]["content"]

    # A statement the checker rejects is flagged by level 2, with the statement to highlight.
    fake_llm.unsupported = [1]
    _, msg = _ask(an, alfa["id"])
    assert [(i["level"], i["kind"]) for i in msg["check"]["issues"]] == [([2], "statement")]
    assert msg["check"]["issues"][0]["text"] in msg["content"]


def test_wrong_value_found_by_both_levels_and_no_citations(super_admin, fake_llm):
    _provider(super_admin)
    alfa, _ = _setup(super_admin)
    an = _analyst(super_admin)
    fake_llm.reply_override = _answer("Call **Mario Rossi**, +39 085 999 0000 [1].")
    _, msg = _ask(an, alfa["id"])
    assert [(i["level"], i["text"]) for i in msg["check"]["issues"]] == [([1], "+39 085 999 0000")]
    fake_llm.unsupported = [1]
    _, msg = _ask(an, alfa["id"])
    assert [(i["level"], i["text"]) for i in msg["check"]["issues"]] == [([1, 2], "+39 085 999 0000")]
    fake_llm.unsupported = []
    fake_llm.reply_override = _answer("Escalate to Mario Rossi.")
    _, msg = _ask(an, alfa["id"])
    assert [i["kind"] for i in msg["check"]["issues"]] == ["no_citations"]


def test_hide_mode_rewrites_once_then_hides(super_admin, fake_llm):
    _provider(super_admin)
    alfa, _ = _setup(super_admin)
    an = _analyst(super_admin)
    _mode(super_admin, alfa["id"], "hide")
    fake_llm.reply_override = _answer("Call **Mario Rossi**, +39 085 999 0000 [1].")
    ex, msg = _ask(an, alfa["id"])
    assert ex["answer"]["status"] == "not_found" and "did not match the sources" in ex["answer"]["content"]
    assert msg["check"]["hidden"] is True and "hidden_answer" not in msg["check"] and "999" not in json.dumps(msg)
    # The second attempt was told what was wrong.
    assert "previous draft of this answer was rejected" in fake_llm.requests[-1]["body"]["messages"][-1]["content"]
    # A correct answer passes at once.
    fake_llm.reply_override = None
    ex, msg = _ask(an, alfa["id"])
    assert ex["answer"]["status"] == "ok" and ex["answer"]["check"]["level2"] == "ok"


def test_off_mode_and_unavailable_checker(super_admin, fake_llm):
    _provider(super_admin)
    alfa, _ = _setup(super_admin)
    an = _analyst(super_admin)
    _mode(super_admin, alfa["id"], "off")
    n = len(fake_llm.check_requests)
    _, msg = _ask(an, alfa["id"])
    assert msg["check"]["level2"] == "off" and len(fake_llm.check_requests) == n
    # A checker that cannot answer: the answer stays, the check says it is not available.
    checker = super_admin.post("/api/llm/providers", json={"name": "Checker", "kind": "openai_chat", "base_url": "http://down.example/v1",
                                                           "model": "small", "role": "checker"}).json()
    _mode(super_admin, alfa["id"], "warn", checker["id"])
    fake_llm.fail["down.example"] = 500
    ex, msg = _ask(an, alfa["id"])
    assert ex["answer"]["status"] == "ok" and msg["check"]["level2"] == "unavailable"


def test_which_model_checks(super_admin, fake_llm):
    _provider(super_admin)
    alfa, beta = _setup(super_admin)
    an = _analyst(super_admin)
    c1 = super_admin.post("/api/llm/providers", json={"name": "Checker A", "kind": "openai_chat", "base_url": "http://checker-a/v1",
                                                      "model": "small", "role": "checker"}).json()
    c2 = super_admin.post("/api/llm/providers", json={"name": "Checker B", "kind": "openai_chat", "base_url": "http://checker-b/v1",
                                                      "model": "small", "role": "checker"}).json()
    assert c1["is_default"] and not c2["is_default"]  # adding a second model never changes the default
    _ask(an, alfa["id"])
    assert "checker-a" in fake_llm.check_requests[-1]["url"]
    assert super_admin.post(f"/api/llm/providers/{c2['id']}/default").json()["is_default"]
    _ask(an, alfa["id"])
    assert "checker-b" in fake_llm.check_requests[-1]["url"]
    # A customer with its own LLM: its data stays with that provider.
    own = _provider(super_admin, name="Own", base_url="http://own-llm/v1", kind="openai_chat")
    assert super_admin.put(f"/api/tenants/{alfa['id']}/llm", json={"provider_id": own["id"]}).status_code == 200
    _ask(an, alfa["id"])
    assert "own-llm" in fake_llm.check_requests[-1]["url"]
    # ... unless a checker is chosen for it. Roles are kept apart.
    assert super_admin.put(f"/api/tenants/{alfa['id']}/llm", json={"provider_id": own["id"], "checker_id": c1["id"]}).status_code == 200
    _ask(an, alfa["id"])
    assert "checker-a" in fake_llm.check_requests[-1]["url"]
    assert super_admin.put(f"/api/tenants/{alfa['id']}/llm", json={"checker_id": own["id"]}).status_code == 422
    assert super_admin.put(f"/api/tenants/{alfa['id']}/llm", json={"provider_id": c1["id"]}).status_code == 422
    assert super_admin.delete(f"/api/llm/providers/{c1['id']}").status_code == 409  # in use by Alfa
    # Usage rows for the checks.
    rows = {r["provider"] for r in super_admin.get("/api/usage", params={"days": 1}).json()["rows"]}
    assert {"Checker A · answer check", "Checker B · answer check", "Own · answer check"} <= rows


def test_sentence_checker_format(super_admin, fake_llm):
    _provider(super_admin)
    alfa, _ = _setup(super_admin)
    an = _analyst(super_admin)
    super_admin.post("/api/llm/providers", json={"name": "MiniCheck", "kind": "openai_chat", "base_url": "http://ollama:11434/v1",
                                                  "model": "bespoke-minicheck", "role": "checker"})
    fake_llm.minicheck_no = ["Mario Rossi"]
    _, msg = _ask(an, alfa["id"])
    assert fake_llm.check_requests[-1]["body"]["messages"][-1]["content"].startswith("Document: ")
    assert [i["level"] for i in msg["check"]["issues"]] == [[2]]


def test_flagged_answer_goes_back_with_a_note(super_admin, fake_llm):
    _provider(super_admin)
    alfa, _ = _setup(super_admin)
    an = _analyst(super_admin)
    fake_llm.reply_override = _answer("Call **Mario Rossi**, +39 085 999 0000 [1].")
    ex, _ = _ask(an, alfa["id"])
    fake_llm.reply_override = None
    an.post(f"/api/chats/{ex['chat']['id']}/messages", json={"message": "and the backup contact?"})
    history = fake_llm.requests[-1]["body"]["messages"]
    assert "Automatic check" in history[1]["content"] and "+39 085 999 0000" in history[1]["content"]
    # The shared chat shows the same check.
    tok = an.post(f"/api/chats/{ex['chat']['id']}/share").json()["url"].rsplit("/", 1)[1]
    shared = an.get(f"/api/shared/{tok}").json()
    assert shared["messages"][1]["check"]["issues"][0]["text"] == "+39 085 999 0000"


def test_temperature_and_checker_test_button(super_admin, fake_llm):
    _provider(super_admin)
    alfa, _ = _setup(super_admin)
    an = _analyst(super_admin)
    _ask(an, alfa["id"])
    assert fake_llm.requests[-1]["body"]["temperature"] == 0 and fake_llm.check_requests[-1]["body"]["temperature"] == 0
    c = super_admin.post("/api/llm/providers", json={"name": "Checker", "kind": "anthropic", "base_url": "https://api.anthropic.com",
                                                     "model": "claude-haiku-5-5", "api_key": "k", "role": "checker"}).json()
    r = super_admin.post(f"/api/llm/providers/{c['id']}/test").json()
    assert r["ok"] is False and "did not catch" in r["error"]
    fake_llm.unsupported = [2]
    assert super_admin.post(f"/api/llm/providers/{c['id']}/test").json()["ok"] is True


def test_models_that_refuse_temperature_are_asked_again_without_it():
    import httpx
    from app.services import llm

    bodies = []

    def handle(request):
        body = json.loads(request.content)
        bodies.append(body)
        if "temperature" in body:
            return httpx.Response(400, json={"error": {"message": "Unsupported value: 'temperature' does not support 0"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    llm.set_transport(httpx.MockTransport(handle))
    try:
        cfg = {"name": "o", "kind": "openai_chat", "base_url": "https://api.openai.com/v1", "model": "o-model", "api_key": "k", "options": {}}
        assert llm.call_provider(cfg, "s", [llm.Turn("user", "q")]).text == "ok"
        assert "temperature" in bodies[0] and "temperature" not in bodies[1]
    finally:
        llm.set_transport(None)


# --- Robustness ------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["Logs from 2023-2024 [1].", "Since 2024-05-12 [1].", "About 1.000.000 events [1].",
                                  "Between 1000 - 2000 events [1].", "Keep 10,000,000 rows [1]."])
def test_numbers_that_are_not_phone_numbers(text):
    assert [v for v in values.extract(text) if v.kind == "phone"] == []


def test_hidden_answer_goes_back_without_a_note():
    from app.services.answer_check import history_note
    assert history_note({"issues": [{"level": [1], "kind": "value"}], "hidden": True}) == ""


def test_hide_mode_when_the_rewrite_fails(super_admin, fake_llm, monkeypatch):
    from app.api.routes import chats as chat_routes
    from app.services.llm import LLMError
    _provider(super_admin)
    alfa, _ = _setup(super_admin)
    an = _analyst(super_admin)
    _mode(super_admin, alfa["id"], "hide")
    real = chat_routes.answering.answer

    def answer(*a, correction=None, **kw):
        if correction:
            raise LLMError("provider down")
        return real(*a, **kw)
    monkeypatch.setattr(chat_routes.answering, "answer", answer)
    fake_llm.reply_override = _answer("Call **Mario Rossi**, +39 085 999 0000 [1].")
    ex, msg = _ask(an, alfa["id"])
    assert ex["answer"]["status"] == "not_found" and msg["check"]["hidden"] is True and "999" not in json.dumps(msg)


def test_a_broken_check_never_breaks_the_chat(super_admin, fake_llm, monkeypatch):
    from app.services import answer_check
    _provider(super_admin)
    alfa, _ = _setup(super_admin)
    an = _analyst(super_admin)

    def boom(*a, **kw):
        raise ValueError("bug")
    monkeypatch.setattr(answer_check, "level2", boom)
    monkeypatch.setattr(answer_check, "level1", boom)
    ex, msg = _ask(an, alfa["id"])
    assert ex["answer"]["status"] == "ok" and msg["check"]["level2"] == "unavailable"
    # Hide mode shows only checked answers: the chat still works, the unchecked answer is not shown.
    _mode(super_admin, alfa["id"], "hide")
    ex, msg = _ask(an, alfa["id"])
    assert ex["answer"]["status"] == "not_found" and msg["check"]["level2"] == "unavailable" and msg["check"]["hidden"]
    assert "could not be checked" in ex["answer"]["content"]


def test_a_crash_around_the_check_keeps_the_answer(super_admin, fake_llm, monkeypatch):
    from app.api.routes import chats as chat_routes

    def boom(*a, **kw):
        raise ValueError("bug")
    _provider(super_admin)
    alfa, _ = _setup(super_admin)
    an = _analyst(super_admin)
    monkeypatch.setattr(chat_routes.check_runner, "before_save", boom)
    ex, msg = _ask(an, alfa["id"])
    assert ex["answer"]["status"] == "ok" and msg["check"]["level2"] == "unavailable"


def test_sections_do_not_lend_citations_code_and_tables_are_checked():
    from app.services.answer_check import level1, units

    passages = {1: "Isolate hosts. Call 06 1111 2222."}
    a = "## Containment [1]\n- Isolate the host from the network\n## Communication\n- Inform the customer's CISO by phone right away"
    assert [(i["kind"], i["text"]) for i in level1(a, [{"n": 1}], passages)] == [("uncited", "Inform the customer's CISO by phone right away")]
    a = "## Containment [1]\n### Network\n- Isolate the host from the network now"
    assert [u.cites for u in units.split(a)] == [[1], [1], [1]]  # a sub-heading still hangs from its section (and is checked)
    # Code is what analysts copy: its values are checked against the lead line's passages.
    issues = level1("Steps [1]:\n```\n# list sessions\nquser /server:10.0.0.1\n```", [{"n": 1}], passages)
    # ... and every line must be in them as written: a command the passages do not have is flagged.
    assert ("value", "10.0.0.1") in [(i["kind"], i["text"]) for i in issues]
    assert ("value", "quser") in [(i["kind"], i["text"]) for i in issues]
    issues = level1("| SOC | 06 9999 0000 |\n|---|---|\nThe answer above [1].", [{"n": 1}], passages)
    assert [(i["kind"], i["text"]) for i in issues] == [("value", "06 9999 0000")]


VALUES_SRC = ("SOC: 0851112233, 08:00-20:00. Night 9:00 PM. INC0012345, CVE-2024-1234, 10.0.0.5:8080, retention "
              "6 months, 25%, T1059.001. Call +39 333 1234567. Date 2024-03-01.")


@pytest.mark.parametrize("answer,flagged", [
    ("Call 0851112299 08:00-20:00 [1].", ["0851112299"]),            # a phone next to a time is still read
    ("Call 02 1234 5670 - 02 1234 5679 [1].", ["02 1234 5670", "02 1234 5679"]),
    ("Mobile 331234567 [1].", ["331234567"]),                         # a digit missing is another number
    ("Mobile 333 1234567 [1].", []),                                  # the same number without +39
    ("At 9:00 AM [1].", ["9:00 AM"]),
    ("At 21:00 [1].", []),                                            # 9:00 PM
    ("cve-2024-1235 [1].", ["cve-2024-1235"]),
    ("INC0012346 [1].", ["INC0012346"]),
    ("10.0.0.5:8081 [1].", ["10.0.0.5:8081"]),
    ("Kept 3 months [1].", ["3 months"]),
    ("50 percent [1].", ["50 percent"]),
    ("T1059.002 [1].", ["T1059.002"]),
    ("On 1/3/2024 [1].", []),
    ("Call 0851112233 (24/7) [1].", []),
    ("SOC 085 111 2233 [1].", []),                           # no-break spaces
    ("CVE‑2024‑1234 [1].", []),                              # non-breaking hyphens
])
def test_value_forms(answer, flagged):
    from app.services.answer_check import level1
    assert [i["text"] for i in level1(answer, [{"n": 1}], {1: VALUES_SRC})] == flagged


def test_verdicts_labelled_like_the_statements_and_cut_not_found():
    from app.services.answer import _parse_json
    data = _parse_json('{"answer": "Not in the documents.", "not_found": true, "followups": ["Who')
    assert data == {"answer": "Not in the documents.", "_cut": False, "not_found": True}


# --- Headings and "not documented" sentences are not claims (0.6.9) -------------------------

def test_headings_and_absence_sentences_are_not_sent_to_the_checker():
    from app.services.answer_check import judge as judge_mod
    from app.services.answer_check.units import not_a_claim, split

    answer = ("**Triage (passi comuni a tutti gli alert SentinelOne EDR)** [1]\n\n"
              "1. Analizzare il process tree [1].\n\n"
              "**Escalation entro 30 minuti** [2]\n\n"
              "Non c'è documentazione su come bloccare l'hash sospetto.\n"
              "Non c'è documentazione: chiamare il 3331234567 [2].")
    flags = {u.plain: not_a_claim(u) for u in split(answer)}
    assert flags["Triage (passi comuni a tutti gli alert SentinelOne EDR)"] is True
    assert flags["Analizzare il process tree"] is False
    assert flags["Escalation entro 30 minuti"] is False          # a value of its own
    assert flags["Non c'è documentazione su come bloccare l'hash sospetto"] is True
    assert any(not v for k, v in flags.items() if "3331234567" in k)  # a number: still checked
    sent = []

    def fake_group(cfg, group, units, passages, timeout, label, deadline):
        sent.extend(units[i].plain for i, _ in group)
        return [], 0, 0
    real = judge_mod._judge_group
    judge_mod._judge_group = fake_group
    try:
        judge_mod.judge({"name": "x", "model": "m"}, split(answer), {1: "process tree", 2: "escalation 30 minutes 3331234567"})
    finally:
        judge_mod._judge_group = real
    assert "Analizzare il process tree" in sent and not any(s.startswith("Triage") for s in sent)
    assert not any(s.startswith("Non c'è documentazione su come") for s in sent)


# --- Conditions are not negations; a right statement under the wrong citation (0.6.10) ---------

P1_ROW = ("| P1 - Critica | Aprire ticket prioritario, avviare chiamata e inviare notifica contestuale. | "
          "Security Manager + IT on-call; CSIRT; OT se coinvolto; CISO secondo impatto | Entro 15 m | "
          "In assenza di risposta chiamare il sostituto e scalare al livello successivo dopo 10 minuti documentando ogni tentativo |")
P2_ROW = ("| P2 - Alta | Aprire ticket alta priorità e contattare il referente tecnico. | Security Manager + owner del "
          "sistema; CSIRT se confermato/probabile. | Entro 30 m | Secondo contatto dopo 15 minuti senza risposta, poi "
          "escalation al CISO o Service Manager in base al rischio |")


@pytest.mark.parametrize("statement, row", [
    ("Se non risponde, chiamare il sostituto e scalare al livello successivo dopo 10 minuti, documentando ogni tentativo", P1_ROW),
    ("Se non c'è risposta, secondo contatto dopo 15 minuti ed escalation al CISO o Service Manager in base al rischio", P2_ROW),
    ("If there is no answer, call the deputy and escalate after 10 minutes", "No answer within 10 minutes: call the deputy and escalate."),
])
def test_a_condition_with_not_is_not_the_opposite(statement, row):
    from app.services.answer_check import structure
    assert structure.negation(statement, [row]) == []


def test_a_real_negation_is_still_the_opposite():
    from app.services.answer_check import structure
    assert structure.negation("Non avviare chiamata e non inviare notifica contestuale per P1 Critica al Security Manager", [P1_ROW])
    assert structure.negation("Do not isolate the domain controllers during an incident", ["Isolate the domain controllers during an incident."])


def test_right_statement_under_the_wrong_citation():
    from app.services import answer_check
    passages = {1: "Escalation: call the Security Manager on 3331234567 for every P1 incident.",
                2: "If the Security Manager does not answer within 10 minutes, call the deputy Laura Bianchi on 3339876543."}
    content = ("**P1 incidents** [1]\n\n"
               "1. Call the Security Manager on 3331234567.\n"
               "2. Call the deputy Laura Bianchi on 3339876543 within 10 minutes.\n\n"
               "Every attempt is logged [2].")
    issues = answer_check.level1(content, [{"n": 1}, {"n": 2}], passages)
    wrong = [i for i in issues if i.get("wrong_source")]
    assert len(wrong) == 1 and "passage 2" in wrong[0]["reason"] and wrong[0]["cites"] == [2]
    assert not [i for i in issues if i.get("kind") == "value"]


# --- Customer names and the General Knowledge Base are labels, not values (0.6.10) -------------

def test_customer_and_knowledge_base_names_are_not_checked_as_values():
    from app.services import answer_check
    passages = {1: "P3/P4: usare il portale ITSM, salvo indicazioni differenti del cliente.",
                2: "P3: analisi L1/L2 secondo playbook e notifica secondo SLA e contesto. P4: gestione ordinaria, tuning se ricorrente e chiusura motivata."}
    citations = [{"n": 1, "tenant": "Customer #2", "is_general": False}, {"n": 2, "tenant": "General Knowledge Base", "is_general": True}]
    for name in ("Customer #2", "Cliente #2"):
        content = (f"Per gli eventi P3/P4 la documentazione di {name} indica di utilizzare il portale ITSM, salvo indicazioni "
                   "differenti del cliente [1].\n\nLa Knowledge Base generale descrive il trattamento: per P3 analisi L1/L2 "
                   "secondo playbook e notifica secondo SLA e contesto; per P4 gestione ordinaria, tuning se ricorrente e chiusura motivata [2].")
        assert answer_check.level1(content, citations, passages) == [], name


def test_the_checker_sees_whose_each_passage_is():
    from app.services import answer_check
    out = answer_check.labelled({1: "usare il portale ITSM", 2: "x"}, [{"n": 1, "tenant": "Customer #2"}, {"n": 2, "tenant": "General Knowledge Base"}])
    assert out[1].startswith("Source: Customer #2\n") and out[2].startswith("Source: General Knowledge Base\n")


# --- The "general procedure" line is not a fact (0.6.12) ----------------------------------------

def test_the_general_knowledge_base_intro_line_needs_no_citation():
    from app.services import answer_check
    passages = {1: "Il playbook copre triage, analisi, contenimento, comunicazione al cliente e chiusura."}
    citations = [{"n": 1, "tenant": "General Knowledge Base", "is_general": True}]
    content = ("La documentazione del Cliente #2 non descrive la gestione generale di un allarme. Riporto la procedura "
               "generale della General Knowledge Base.\n\nIl playbook copre triage, analisi, contenimento, "
               "comunicazione al cliente e chiusura [1].")
    assert answer_check.level1(content, citations, passages) == []
    # A fact after the same opening is still a fact.
    for content2 in ("Riporto la procedura generale: isolare subito tutti gli host del cliente.",
                     "Riporto la procedura generale, isolare subito tutti gli host del cliente."):
        assert any(i["kind"] == "uncited" for i in answer_check.level1(content2, citations, passages)), content2


def test_a_customer_named_in_a_general_knowledge_base_answer_is_a_label():
    """The answer cites only the General Knowledge Base, but names the chat's customer (production)."""
    from app.services import answer_check
    from app.services.answer_check import judge as judge_mod
    from app.services.answer_check.units import split

    passages = {1: "KPI: tempo di presa in carico, tra generazione/ricezione e prima presa in carico SOC; "
                   "tempo di triage, tra presa in carico e prima classificazione documentata. Versione 14."}
    citations = [{"n": 1, "tenant": "General Knowledge Base", "is_general": True}]
    content = ("La documentazione del Cliente #2 non copre questo argomento; riporto la procedura generale della "
               "General Knowledge Base, che definisce i due indicatori così [1]:\n\n"
               "- **Tempo di presa in carico**: tra generazione/ricezione e prima presa in carico SOC.\n"
               "- **Tempo di triage**: tra presa in carico e prima classificazione documentata.")
    issues = answer_check.level1(content, citations, passages, names=["Customer #2", "Customer #1"])
    assert not [i for i in issues if i["kind"] == "value"], issues
    sent = []
    real = judge_mod._judge_group
    judge_mod._judge_group = lambda cfg, group, units, p, t, label, deadline: (sent.extend(units[i].plain for i, _ in group), ([], 0, 0))[1]
    try:
        judge_mod.judge({"name": "x", "model": "m"}, split("La documentazione del Cliente #2 non descrive questi KPI.\n\nTempo di triage [1]."),
                        passages, blank=answer_check.names_blank([], ["Customer #2"]))
    finally:
        judge_mod._judge_group = real
    assert not any("non descrive" in s for s in sent)


# --- Production 1 Dec: clause vs a longer row, sections under a cited lead line (0.6.14) --------

def test_a_clause_is_not_the_opposite_of_a_longer_row():
    from app.services.answer_check import structure
    row = ("| P2 - Alta | Attività fortemente sospetta o riuscita su asset/identità rilevanti, impatto potenziale elevato "
           "ma non ancora confermato. | Malware rilevato su server, accesso anomalo a VPN, persistenza sospetta. |")
    ok = "P2: attività fortemente sospetta o riuscita su asset o identità rilevanti, con impatto potenziale elevato ma non ancora confermato"
    assert structure.negation(ok, [row]) == []
    assert structure.negation("P2: attività fortemente sospetta su asset rilevanti con impatto potenziale elevato e già confermato", [row])


def test_a_cited_lead_line_covers_the_sections_below_and_the_checker_sees_the_heading():
    from app.services import answer_check
    from app.services.answer_check import judge as judge_mod
    from app.services.answer_check.units import split
    passages = {1: "| P3 - Media | Ticket standard con evidenze e richiesta puntuale | Referente SOC cliente o owner tecnico | Entro 4 ore lavorative o SLA contrattuale applicabile |\n"
                   "| P4 - Bassa | Registrare e gestire nel flusso ordinario, con eventuale report periodico | Coda SOC cliente | Nel ciclo ordinario / report |",
                2: "Per i ticket P3/P4 usare il portale ITSM, salvo indicazioni differenti del cliente."}
    citations = [{"n": 1, "tenant": "Customer #2"}, {"n": 2, "tenant": "Customer #2"}]
    content = ("Per il Cliente #2 [1]:\n\n**P3 – Media**\n\n- Prima azione: ticket standard con evidenze e richiesta puntuale.\n"
               "- Tempo obiettivo: entro 4 ore lavorative o SLA contrattuale applicabile.\n- Canale: portale ITSM, salvo indicazioni differenti del cliente [2].\n\n"
               "**P4 – Bassa**\n\n- Prima azione: registrare e gestire nel flusso ordinario, con eventuale report periodico.\n- Destinatari: coda SOC cliente.")
    issues = answer_check.level1(content, citations, passages, names=["Customer #2"])
    assert not [i for i in issues if i["kind"] == "uncited"], issues
    seen = []
    real = judge_mod._judge_group
    try:
        judge_mod.llm.call_provider = judge_mod.llm.call_provider  # untouched
        def capture(cfg, group, units, p, t, label, deadline):
            seen.extend(judge_mod._under(units[i]) + units[i].plain for i, _ in group)
            return [], 0, 0
        judge_mod._judge_group = capture
        judge_mod.judge({"name": "x", "model": "m"}, split(content), passages)
    finally:
        judge_mod._judge_group = real
    assert any(s.startswith('(under the heading "P3 – Media") Canale') for s in seen)


# --- A sentence of a cited item takes its lead line's citation (0.6.14) ----------------------------

def test_an_uncited_sentence_of_a_cited_item_takes_the_lead_lines_citation():
    from app.services import answer_check
    passages = {1: "P1: chiamata al reperibile primario con invio contestuale del ticket; se non risponde si chiama il sostituto.",
                2: "| P1 - Critica | Immediato; primo contatto entro 15 minuti dalla classificazione | Se non c'è risposta, riprovare sul contatto sostituto e scalare al livello successivo dopo 10 minuti, documentando ogni tentativo |\n"
                   "| P2 - Alta | Entro 30 minuti dalla classificazione | Se non c'è risposta, secondo contatto dopo 15 minuti, con escalation al CISO/Service Manager secondo il rischio |"}
    citations = [{"n": 1, "tenant": "Customer #2"}, {"n": 2, "tenant": "Customer #2"}]
    content = ("Per il Cliente #2, la matrice di escalation indica [2]:\n\n"
               "- **P1 – Critica:** tempo obiettivo immediato; primo contatto entro 15 minuti dalla classificazione. Se non c'è risposta, "
               "riprovare sul contatto sostituto e scalare al livello successivo dopo 10 minuti, documentando ogni tentativo [2]. Per P1 "
               "la chiamata va al reperibile primario con invio contestuale del ticket; se non risponde si chiama il sostituto [1].\n"
               "- **P2 – Alta:** entro 30 minuti dalla classificazione. Se non c'è risposta, secondo contatto dopo 15 minuti, con escalation "
               "al CISO/Service Manager secondo il rischio [2].")
    assert [i for i in answer_check.level1(content, citations, passages, names=["Customer #2"]) if i["kind"] == "uncited"] == []
    # Still checked against the lead line's passage: a wrong time is caught.
    bad = content.replace("entro 30 minuti dalla classificazione.", "entro 45 minuti dalla classificazione.")
    assert any(i["kind"] in ("value", "uncited") for i in answer_check.level1(bad, citations, passages, names=["Customer #2"]))
    # Without a cited lead line, the sentence stays uncited.
    plain = content.replace("indica [2]:", "indica:")
    assert any(i["kind"] == "uncited" for i in answer_check.level1(plain, citations, passages, names=["Customer #2"]))
