"""0.11.0: API keys. A key acts for its creator and never has more: only the customers ticked for it
that the creator still has, only its permissions; platform keys never reach customer content."""

from datetime import timedelta

from fastapi.testclient import TestClient

from app.core import db as db_module
from app.models import ApiKey, AuditEvent, Chat
from tests.conftest import login, new_client
from tests.test_chat import _analyst, _provider, _setup
from tests.test_chat import fake_llm as _fake_llm
from tests.test_indexing import _docx, _tenant
from tests.test_tenants_users import _invite_and_accept

fake_llm = _fake_llm


def _ta(c, tenant_ids, email="ta@example.com"):
    _invite_and_accept(c, email, "tenant_admin", tenant_ids=tenant_ids)
    ta = new_client(c.app)
    login(ta, email)
    return ta


def _key(c, scopes, customers=(), all_customers=False, **kw):
    r = c.post("/api/api-keys", json={"name": kw.pop("name", "SOAR"), "scopes": list(scopes), "customer_ids": [x["id"] for x in customers],
                                       "all_customers": all_customers, "days": kw.pop("days", 90), **kw})
    assert r.status_code == 201, r.text
    return r.json()


def _api(c, token):
    """A client with the key only: no cookie, no CSRF header."""
    api = TestClient(c.app)
    api.headers.update({"Authorization": f"Bearer {token}"})
    return api


def test_tenant_key_reaches_only_its_customers(super_admin, fake_llm):
    _provider(super_admin)
    alfa, beta = _setup(super_admin)
    ta = _ta(super_admin, [alfa["id"], beta["id"]])
    created = _key(ta, ["chat:ask", "chat:read"], [alfa])
    token = created["token"]
    assert token.startswith("mts_") and created["key"]["prefix"] in token and created["key"]["status"] == "active"
    assert "token" not in ta.get("/api/api-keys").json()[0]  # shown once
    api = _api(super_admin, token)
    me = api.get("/api/v1/me").json()
    assert me["kind"] == "tenant" and sorted(t["name"] for t in me["customers"]) == ["Alfa", "General Knowledge Base"]
    r = api.post("/api/v1/chats", json={"customer_id": alfa["id"], "question": "Who handles brute force escalation?"})
    assert r.status_code == 201, r.text
    assert "Mario Rossi" in r.json()["answer"]["content"]
    assert api.post("/api/v1/chats", json={"customer_id": beta["id"], "question": "x"}).status_code == 404
    # "Every customer of the key": Alfa only, never Beta, though its creator has Beta.
    api.post("/api/v1/chats", json={"question": "brute force escalation"})
    sent = fake_llm.requests[-1]["body"]["messages"][-1]["content"]
    assert "Mario Rossi" in sent and "Anna Verdi" not in sent
    # The key's chats are not in the creator's list, nor readable there; through the key they are.
    assert ta.get("/api/chats").json() == []
    chat_id = r.json()["chat"]["id"]
    assert ta.get(f"/api/chats/{chat_id}").status_code == 404
    assert len(api.get("/api/v1/chats").json()) == 2 and api.get(f"/api/v1/chats/{chat_id}").status_code == 200
    # Another key does not read them.
    other = _api(super_admin, _key(ta, ["chat:read"], [alfa], name="Other")["token"])
    assert other.get(f"/api/v1/chats/{chat_id}").status_code == 404
    # The log says it was done through the key.
    db = next(db_module.get_db())
    ev = db.query(AuditEvent).filter(AuditEvent.action == "chat.answered").order_by(AuditEvent.ts.desc()).first()
    assert ev.detail["api_key"]["name"] == "SOAR"
    db.close()


def test_permissions_and_kinds(super_admin, fake_llm):
    _provider(super_admin)
    alfa, beta = _setup(super_admin)
    ta = _ta(super_admin, [alfa["id"]])
    api = _api(super_admin, _key(ta, ["documents:read"], [alfa])["token"])
    assert api.post("/api/v1/chats", json={"customer_id": alfa["id"], "question": "x"}).status_code == 403
    assert [d["name"] for d in api.get(f"/api/v1/customers/{alfa['id']}/documents").json()] == ["Escalation.docx"]
    assert api.get(f"/api/v1/customers/{beta['id']}/documents").status_code == 404
    up = api.post(f"/api/v1/customers/{alfa['id']}/documents", files={"file": ("New.docx", _docx("x"), "application/octet-stream")})
    assert up.status_code == 403  # no documents:write
    assert api.get("/api/v1/platform/status").status_code == 403  # a tenant key
    w = _api(super_admin, _key(ta, ["documents:write"], [alfa], name="Sync")["token"])
    up = w.post(f"/api/v1/customers/{alfa['id']}/documents", files={"file": ("New.docx", _docx("Night shift: call Luca"), "application/octet-stream")})
    assert up.status_code == 201, up.text
    # The session cookie never opens /api/v1, and the app's API never takes a key.
    assert ta.get("/api/v1/me").status_code == 401
    assert api.get("/api/chats").status_code == 401


def test_a_key_never_has_more_than_its_creator(super_admin, fake_llm):
    _provider(super_admin)
    alfa, beta = _setup(super_admin)
    gamma = _tenant(super_admin, "Gamma")
    ta = _ta(super_admin, [alfa["id"], beta["id"]])
    # Not a customer it lacks, not all customers, not platform permissions, not the GKB without managing it.
    for body in ({"customer_ids": [gamma["id"]]}, {"customer_ids": [], "all_customers": True}):
        r = ta.post("/api/api-keys", json={"name": "Key x", "scopes": ["chat:ask"], "days": 90, **body})
        assert r.status_code == 403, r.text
    assert ta.post("/api/api-keys", json={"name": "Key x", "scopes": ["logs:read"], "customer_ids": [alfa["id"]], "days": 90}).status_code == 422
    assert ta.post("/api/api-keys", json={"name": "Key x", "scopes": ["chat:ask"], "customer_ids": [alfa["id"]], "days": 7}).status_code == 422
    an = _analyst(super_admin)
    assert an.post("/api/api-keys", json={"name": "Key x", "scopes": ["chat:ask"], "customer_ids": [alfa["id"]], "days": 90}).status_code == 403
    key = _key(ta, ["chat:ask"], [alfa, beta])
    api = _api(super_admin, key["token"])
    # The creator loses Beta: so does the key, at once.
    ta_id = next(u["id"] for u in super_admin.get("/api/users").json() if u["email"] == "ta@example.com")
    r = super_admin.patch(f"/api/users/{ta_id}", json={"tenant_ids": [alfa["id"]], "all_tenants": False})
    assert r.status_code == 200, r.text
    assert sorted(t["name"] for t in api.get("/api/v1/me").json()["customers"]) == ["Alfa", "General Knowledge Base"]
    assert api.post("/api/v1/chats", json={"customer_id": beta["id"], "question": "x"}).status_code == 404
    # The creator is disabled: the key stops, and says only "Invalid API key."
    super_admin.patch(f"/api/users/{ta_id}", json={"is_active": False})
    r = api.get("/api/v1/me")
    assert r.status_code == 401 and r.json()["detail"] == "Invalid API key."


def test_revoke_expiry_and_allowed_networks(super_admin, fake_llm):
    alfa = _tenant(super_admin, "Alfa")
    ta = _ta(super_admin, [alfa["id"]])
    k = _key(ta, ["chat:read"], [alfa], allowed_ips=["10.20.0.0/24"])
    assert k["key"]["allowed_ips"] == ["10.20.0.0/24"]
    api = _api(super_admin, k["token"])
    assert api.get("/api/v1/me").status_code == 401  # the test client is not in 10.20.0.0/24
    open_key = _key(ta, ["chat:read"], [alfa], name="Open")
    api = _api(super_admin, open_key["token"])
    assert api.get("/api/v1/me").status_code == 200
    assert ta.get("/api/api-keys").json()[0]["last_used_at"] is not None
    # Expired.
    db = next(db_module.get_db())
    row = db.get(ApiKey, __import__("uuid").UUID(open_key["key"]["id"]))
    real = row.expires_at
    row.expires_at = real - timedelta(days=200)
    db.commit()
    assert api.get("/api/v1/me").status_code == 401
    row.expires_at = real
    db.commit()
    db.close()
    assert api.get("/api/v1/me").status_code == 200
    # Revoked, by its creator or by a Super Admin; logged with the reason when refused.
    r = super_admin.post(f"/api/api-keys/{open_key['key']['id']}/revoke")
    assert r.status_code == 200 and r.json()["status"] == "revoked"
    assert api.get("/api/v1/me").status_code == 401
    db = next(db_module.get_db())
    denied = db.query(AuditEvent).filter(AuditEvent.action == "api_key.denied").all()
    assert {e.detail["reason"] for e in denied} >= {"address not allowed", "expired", "revoked"}
    db.close()
    # A wrong token or a missing one: the same answer.
    assert _api(super_admin, "mts_nope.nope").get("/api/v1/me").status_code == 401
    assert TestClient(super_admin.app).get("/api/v1/me").status_code == 401


def test_platform_keys(super_admin):
    alfa = _tenant(super_admin, "Alfa")
    super_admin.content.post(f"/api/tenants/{alfa['id']}/documents", files={"file": ("A.docx", _docx("x"), "application/octet-stream")})
    opts = super_admin.direct("GET", "/api/api-keys/options").json()
    assert opts["kind"] == "platform" and opts["customers"] == [] and {s["id"] for s in opts["scopes"]} >= {"logs:read", "status:read"}
    r = super_admin.direct("POST", "/api/api-keys", json={"name": "SIEM", "scopes": ["chat:ask"], "days": 90})
    assert r.status_code == 422  # no customer permissions on a platform key
    k = super_admin.direct("POST", "/api/api-keys", json={"name": "SIEM", "scopes": ["logs:read", "customers:write"], "days": 365}).json()
    api = _api(super_admin, k["token"])
    assert api.get("/api/v1/platform/logs").status_code == 200
    assert api.get("/api/v1/platform/status").status_code == 403  # not ticked
    r = api.post("/api/v1/platform/customers", json={"name": "Delta", "status": "active"})
    assert r.status_code == 201, r.text
    assert api.patch(f"/api/v1/platform/customers/{r.json()['id']}", json={"status": "disabled"}).json()["status"] == "disabled"
    # Never customer content.
    assert api.get(f"/api/v1/customers/{alfa['id']}/documents").status_code == 403
    assert api.post("/api/v1/chats", json={"question": "x"}).status_code == 403
    # A Tenant Admin does not see platform keys; the Super Admin sees all.
    ta = _ta(super_admin, [alfa["id"]])
    _key(ta, ["chat:ask"], [alfa])
    assert [x["kind"] for x in ta.get("/api/api-keys").json()] == ["tenant"]
    assert sorted(x["kind"] for x in super_admin.direct("GET", "/api/api-keys").json()) == ["platform", "tenant"]


def test_tenant_admins_see_only_keys_within_their_customers(super_admin):
    alfa, beta = _tenant(super_admin, "Alfa"), _tenant(super_admin, "Beta")
    both = _ta(super_admin, [alfa["id"], beta["id"]], "both@example.com")
    k = _key(both, ["chat:ask"], [alfa, beta])
    only_alfa = _ta(super_admin, [alfa["id"]], "alfa@example.com")
    assert only_alfa.get("/api/api-keys").json() == []
    assert only_alfa.post(f"/api/api-keys/{k['key']['id']}/revoke").status_code == 404
    mine = _key(only_alfa, ["chat:ask"], [alfa], name="Alfa only")
    assert {x["name"] for x in both.get("/api/api-keys").json()} == {"SOAR", "Alfa only"}
    assert both.post(f"/api/api-keys/{mine['key']['id']}/revoke").status_code == 200


def test_chats_table_keeps_app_chats_apart(super_admin, fake_llm):
    _provider(super_admin)
    alfa, _ = _setup(super_admin)
    ta = _ta(super_admin, [alfa["id"]])
    ta.post("/api/chats", json={"tenant_id": alfa["id"], "message": "brute force escalation"})
    api = _api(super_admin, _key(ta, ["chat:ask", "chat:read"], [alfa])["token"])
    r = api.post("/api/v1/chats", json={"customer_id": alfa["id"], "question": "brute force escalation"}, headers={"Prefer": "respond-async"})
    assert r.status_code == 202, r.text
    a = api.get(f"/api/v1/chats/{r.json()['chat']['id']}/messages/{r.json()['answer']['id']}").json()
    assert a["status"] == "ok"  # the test client runs the background task before returning
    assert len(ta.get("/api/chats").json()) == 1 and len(api.get("/api/v1/chats").json()) == 1
    db = next(db_module.get_db())
    assert db.query(Chat).filter(Chat.api_key_id.isnot(None)).count() == 1
    db.close()
