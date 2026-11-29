"""Regression tests for the second usage campaign on 0.6.4 (every role and function in the lab, with
the six integrations behind vendor emulators; docs/security/review-v0.6.2.md, round W)."""

import io

import pytest
from openpyxl import Workbook

from app.connectors.contract import Record, capped
from app.services import answer_check
from app.services.integrations import live
from app.services.integrations.passages import IntegrationPassage
from tests.conftest import login, new_client, run_jobs
from tests.test_access import _user
from tests.test_chat import _provider, fake_llm  # noqa: F401 - fixture
from tests.test_indexing import _docx, _general, _tenant, _upload
from tests.test_integrations import _world as _integration_world
from tests.test_integrations import desk  # noqa: F401 - fixture
from tests.test_tenants_users import _invite_and_accept

# --- Platform -------------------------------------------------------------------------------

def test_service_status_with_integrations_never_shares_the_session(super_admin, desk, fake_llm):  # noqa: F811
    alfa, _, ta, inst = _integration_world(super_admin)
    for k in range(4):
        r = ta.post(f"/api/tenants/{alfa['id']}/integrations",
                    json={"plugin": "fakedesk", "name": f"Desk {k}", "config": {"url": "https://desk.example.com", "token": "t"}})
        assert r.status_code == 201, r.text
    for _ in range(5):
        r = super_admin.get("/api/platform/status")
        assert r.status_code == 200, r.text
        assert sum(s["category"] == "Integrations" for s in r.json()["services"]) == 5


def test_smtp_sender_can_be_cleared(super_admin):
    super_admin.put("/api/platform/smtp", json={"host": "smtp.example.com", "from_address": "a@example.com"})
    r = super_admin.put("/api/platform/smtp", json={"host": "", "from_address": None})
    assert r.status_code == 200 and r.json()["from_address"] == "" and r.json()["host"] == ""
    # A field left out keeps its value.
    super_admin.put("/api/platform/smtp", json={"from_address": "b@example.com"})
    assert super_admin.put("/api/platform/smtp", json={"port": 2525}).json()["from_address"] == "b@example.com"


def test_logs_keep_the_name_of_a_deleted_customer(super_admin):
    t = _tenant(super_admin, "Gone Ltd")
    super_admin.patch(f"/api/tenants/{t['id']}", json={"status": "active"})
    assert super_admin.request("DELETE", f"/api/tenants/{t['id']}", json={"confirm_name": "Gone Ltd"}).status_code == 204
    rows = super_admin.get("/api/logs", params={"tenant_id": t["id"]}).json()["items"]
    assert rows and all(r["tenant"] == "Gone Ltd" for r in rows)
    assert {r["action"] for r in rows} >= {"tenant.created", "tenant.updated", "tenant.deleted"}


def test_no_change_is_not_logged(super_admin):
    t = _tenant(super_admin, "Same")
    before = len(super_admin.get("/api/logs", params={"action": "tenant.updated"}).json()["items"])
    super_admin.patch(f"/api/tenants/{t['id']}", json={"name": "Same", "settings": {"include_general": True}})
    assert len(super_admin.get("/api/logs", params={"action": "tenant.updated"}).json()["items"]) == before


def test_general_knowledge_base_takes_only_its_own_settings(super_admin):
    g = _general(super_admin)
    r = super_admin.patch(f"/api/tenants/{g['id']}", json={"settings": {"suggested_followups": False}})
    assert r.status_code == 422 and "approval_by_another" in r.text
    assert super_admin.patch(f"/api/tenants/{g['id']}", json={"settings": {"approval_by_another": True}}).status_code == 200


def test_names_drop_invisible_characters(super_admin):
    r = super_admin.post("/api/tenants", json={"name": "Acme‮ Bank​"})
    assert r.status_code == 201 and r.json()["name"] == "Acme Bank"
    assert r.json()["slug"] == "acme-bank"
    assert super_admin.post("/api/tenants", json={"name": "  Ünï  "}).json()["slug"] == "uni"
    assert super_admin.post("/api/tenants", json={"name": "​​X"}).status_code == 422  # one letter left
    me = super_admin.patch("/api/auth/me", json={"full_name": "Ada‮ Lovelace"}).json()
    assert me["full_name"] == "Ada Lovelace"


# --- Users ----------------------------------------------------------------------------------

def test_unlock_and_self_protections(super_admin):
    t = _tenant(super_admin, "Alfa")
    _invite_and_accept(super_admin, "an@example.com", "analyst", t["id"])
    users = {u["email"]: u for u in super_admin.get("/api/users").json()}
    anon = new_client(super_admin.app)
    for _ in range(5):
        anon.post("/api/auth/login", json={"email": "an@example.com", "password": "wrong-password-1"})
    uid = users["an@example.com"]["id"]
    assert next(u for u in super_admin.get("/api/users").json() if u["id"] == uid)["locked"]
    assert super_admin.post(f"/api/users/{uid}/unlock").status_code == 204
    assert super_admin.post(f"/api/users/{uid}/unlock").status_code == 409  # not locked any more
    c = new_client(super_admin.app)
    login(c, "an@example.com")
    me = super_admin.get("/api/auth/me").json()
    assert super_admin.post(f"/api/users/{me['id']}/reset-2fa").status_code == 400
    _invite_and_accept(super_admin, "sa2@example.com", "super_admin")
    r = super_admin.patch(f"/api/users/{me['id']}", json={"role": "tenant_admin", "tenant_ids": [t["id"]]})
    assert r.status_code == 403  # never yourself, also with another super-admin left


def test_errors_say_what_is_refused(super_admin):
    alfa = _tenant(super_admin, "Alfa")
    ta = _user(super_admin, "ta@example.com", "tenant_admin", tenant_ids=[alfa["id"]])
    r = ta.post("/api/invitations", json={"email": "x@example.com", "full_name": "X", "role": "super_admin", "tenant_ids": []})
    assert r.status_code == 403 and "super-admin role" in r.text
    r = ta.post("/api/invitations", json={"email": "y@example.com", "full_name": "Y", "role": "analyst", "tenant_ids": []})
    assert r.status_code == 403 and "without customers" in r.text


def test_users_by_customer_and_general_knowledge_base_managers(super_admin):
    alfa, beta, g = _tenant(super_admin, "Alfa"), _tenant(super_admin, "Beta"), _general(super_admin)
    ta = _user(super_admin, "ta@example.com", "tenant_admin", tenant_ids=[alfa["id"], beta["id"], g["id"]])
    _invite_and_accept(super_admin, "a@example.com", "analyst", alfa["id"])
    _invite_and_accept(super_admin, "b@example.com", "analyst", beta["id"])
    emails = {u["email"] for u in ta.get("/api/users", params={"tenant_id": alfa["id"]}).json()}
    assert "a@example.com" in emails and "b@example.com" not in emails
    # Who manages the knowledge base gives the same permission, also alone.
    r = ta.post("/api/invitations", json={"email": "kb@example.com", "full_name": "KB", "role": "tenant_admin", "tenant_ids": [g["id"]]})
    assert r.status_code == 201, r.text


def test_usage_of_one_customer(super_admin):
    alfa, beta = _tenant(super_admin, "Alfa"), _tenant(super_admin, "Beta")
    ta = _user(super_admin, "ta@example.com", "tenant_admin", tenant_ids=[alfa["id"]])
    assert ta.get("/api/usage", params={"tenant_id": alfa["id"]}).status_code == 200
    assert ta.get("/api/usage", params={"tenant_id": beta["id"]}).status_code == 404
    assert super_admin.get("/api/usage", params={"tenant_id": beta["id"]}).status_code == 200


def test_tenant_llm_form_refuses_a_stale_save(super_admin):
    t = _tenant(super_admin, "Alfa")
    first = super_admin.get(f"/api/tenants/{t['id']}/llm").json()
    r = super_admin.put(f"/api/tenants/{t['id']}/llm", json={"answer_check": "hide", "version": first["version"]})
    assert r.status_code == 200 and r.json()["answer_check"] == "hide"
    r = super_admin.put(f"/api/tenants/{t['id']}/llm", json={"answer_check": "warn", "version": first["version"]})
    assert r.status_code == 409


# --- Documents ------------------------------------------------------------------------------

def test_an_older_waiting_version_cannot_replace_a_newer_one(super_admin):
    t = _tenant(super_admin, "Alfa")
    super_admin.patch(f"/api/tenants/{t['id']}", json={"settings": {"require_approval": True}})
    v1 = _upload(super_admin, t["id"], "Esc.docx", _docx("first"))
    run_jobs(super_admin)
    base = f"/api/tenants/{t['id']}/documents/versions"
    assert super_admin.post(f"{base}/{v1['id']}/approve").status_code == 200
    v2 = _upload(super_admin, t["id"], "Esc.docx", _docx("second, waiting"))
    run_jobs(super_admin)
    super_admin.patch(f"/api/tenants/{t['id']}", json={"settings": {"require_approval": False}})
    _upload(super_admin, t["id"], "Esc.docx", _docx("third, in use"))
    run_jobs(super_admin)
    r = super_admin.post(f"{base}/{v2['id']}/approve")
    assert r.status_code == 409 and "newer version" in r.text
    assert super_admin.post(f"{base}/{v2['id']}/reject").status_code == 200


def _book() -> bytes:
    wb = Workbook()
    wb.active.title = "Now"
    wb.active["A1"], wb.active["B1"] = "Contact", "+39 02 1111 2222"
    old = wb.create_sheet("Old")
    old["A1"], old["B1"] = "Contact", "+39 02 9999 0000"
    old.sheet_state = "hidden"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def test_hidden_sheets_read_after_the_setting_by_uploading_again(super_admin):
    t = _tenant(super_admin, "Alfa")
    data = _book()
    v1 = _upload(super_admin, t["id"], "Rota.xlsx", data)
    run_jobs(super_admin)
    pages = super_admin.get(f"/api/tenants/{t['id']}/documents/versions/{v1['id']}/pages").json()
    hidden = next(p for p in pages if "Old" in p["label"])
    assert "hidden_sheet" in hidden["flags"] and "empty" not in hidden["flags"]
    r = super_admin.post(f"/api/tenants/{t['id']}/documents", files={"file": ("Rota.xlsx", data, "application/octet-stream")})
    assert r.status_code == 409  # identical, and nothing would change
    super_admin.patch(f"/api/tenants/{t['id']}", json={"settings": {"read_hidden_sheets": True}})
    v2 = _upload(super_admin, t["id"], "Rota.xlsx", data)
    run_jobs(super_admin)
    pages = super_admin.get(f"/api/tenants/{t['id']}/documents/versions/{v2['id']}/pages").json()
    assert "9999" in next(p for p in pages if "Old" in p["label"])["text"]


def test_a_library_error_inside_a_file_is_a_plain_message():
    import struct

    from app.worker.tasks import _user_message

    assert "could not be read" in _user_message(struct.error("'L' format requires 0 <= number <= 4294967295"))
    assert _user_message(ValueError("The file contains no readable text.")) == "The file contains no readable text."


# --- Chats ----------------------------------------------------------------------------------

def test_answers_of_a_deleted_customer_are_removed_not_hidden(super_admin, fake_llm):
    from app.models import Chat, ChatMessage
    from app.services.chat_visibility import Visibility

    msg = ChatMessage(role="assistant", content="x", status="ok", citations=[], check={"redacted": True})
    chat = Chat(scope_tenant_id=None)
    assert Visibility.reason(Visibility.__new__(Visibility), chat, msg) == "deleted"


# --- Integrations ---------------------------------------------------------------------------

def _passage(text, kind="user", rid="mario@acme.com", more=False):
    import uuid

    return IntegrationPassage(tenant_id=uuid.uuid4(), tenant_name="Acme", integration_id=uuid.UUID(int=1), integration_name="Entra",
                              product="Entra ID", record_kind=kind, record_id=rid, url=None, text=text, more=more)


def test_two_records_of_the_same_object_are_both_kept():
    out = live.Live(passages=[_passage("User mario: blocked"), _passage("Last 10 sign-ins: ..."), _passage("User mario: blocked")])
    live._cap(out)
    assert [p.text for p in out.passages] == ["User mario: blocked", "Last 10 sign-ins: ..."]


def test_a_list_cut_by_the_plugin_says_so():
    records = capped([Record(kind="ticket", id=f"T-{i}", title="t") for i in range(6)], 5)
    assert len(records) == 5 and records[-1].more and not records[0].more
    out = live.Live(passages=[_passage("T-1", "ticket", "T-1"), _passage("T-5", "ticket", "T-5", more=True)])
    live._cap(out)
    assert any("may be incomplete" in n for n in out.notes)


def test_defender_does_not_take_a_word_for_an_ipv6_address():
    import re

    from mentis_defender import IP

    assert not re.fullmatch(IP, "cafe") and re.fullmatch(IP, "2001:db8::17") and re.fullmatch(IP, "10.0.0.5")


def test_private_addresses_refused_when_saved(super_admin, desk, fake_llm):  # noqa: F811
    alfa, _, ta, inst = _integration_world(super_admin)
    for url in ("https://127.0.0.1", "https://169.254.169.254", "https://10.20.30.40", "http://desk.example.com"):
        r = ta.post(f"/api/tenants/{alfa['id']}/integrations",
                    json={"plugin": "fakedesk", "name": url[-12:], "config": {"url": url, "token": "t"}})
        assert r.status_code == 422, (url, r.text)


# --- Answer check -----------------------------------------------------------------------------

def test_general_knowledge_base_answer_when_the_customer_covers_it():
    passages = {1: "Phishing: reset the user's password and open a P3 ticket within 4 hours.",
                2: "Nordwind phishing: do not reset passwords; the identity team decides. Escalate as P2 within 1 hour."}
    issues = answer_check.level1("For phishing, reset the user's password and open a P3 ticket [1].", [{"n": 1}], passages, general={1})
    assert any("customer's own documentation" in (i.get("reason") or "") for i in issues)
    assert answer_check.level1("Escalate as P2 within 1 hour [2].", [{"n": 2}], passages, general={1}) == []


def test_all_customers_take_the_strictest_check():
    from app.models import Tenant
    from app.services import all_customers

    a = Tenant(name="A", slug="a", settings={"answer_check": "warn"})
    b = Tenant(name="B", slug="b", settings={"answer_check": "hide"})
    c = Tenant(name="C", slug="c", settings={"answer_check": "off"})
    assert all_customers.check_mode([a, b, c]) == "hide"
    assert all_customers.check_mode([a, c]) == "warn"


def test_all_customers_leave_out_a_customer_with_its_own_model(super_admin, fake_llm):
    _provider(super_admin, name="Platform")  # the first one: the platform default answers "All customers"
    own = _provider(super_admin, name="Own", model="own-model")
    alfa, beta = _tenant(super_admin, "Alfa"), _tenant(super_admin, "Beta")
    for t in (alfa, beta):
        super_admin.patch(f"/api/tenants/{t['id']}", json={"status": "active"})
    super_admin.put(f"/api/tenants/{beta['id']}/llm", json={"provider_id": own["id"]})
    _upload(super_admin, alfa["id"], "A.docx", _docx("Escalate brute force attacks to Mario Rossi phone 111"))
    _upload(super_admin, beta["id"], "B.docx", _docx("Escalate brute force attacks to Anna Verdi phone 222"))
    run_jobs(super_admin)
    an = _user(super_admin, "an@example.com", "analyst", tenant_ids=[alfa["id"], beta["id"]])
    r = an.post("/api/chats", json={"tenant_id": None, "message": "who handles brute force attacks"})
    assert r.status_code == 201, r.text
    sent = fake_llm.requests[-1]["body"]
    assert "Anna Verdi" not in str(sent)  # Beta's documentation never went to the platform model
    assert "Not searched: Beta" in r.json()["answer"]["content"]


@pytest.mark.parametrize("answer", ["ciao", "hello"])
def test_a_greeting_is_a_guide_not_a_not_found(super_admin, fake_llm, answer):
    alfa = _tenant(super_admin, "Alfa")
    _provider(super_admin)
    an = _user(super_admin, "an@example.com", "analyst", tenant_ids=[alfa["id"]])
    r = an.post("/api/chats", json={"tenant_id": alfa["id"], "message": answer}).json()
    assert r["answer"]["status"] == "not_found" and r["answer"]["guide"] is True
