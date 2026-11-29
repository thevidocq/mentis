"""Authenticator management by admins: reset, and password-only sign-in for analysts and tenant admins."""
from sqlalchemy import select

from app.core import db as db_module
from app.models import AuditEvent
from tests.conftest import PASSWORD, login, new_client
from tests.test_tenants_users import _create_tenant, _invite_and_accept


def _uid(c, email):
    return next(u["id"] for u in c.get("/api/users").json() if u["email"] == email)


def _world(sa):
    alfa = _create_tenant(sa, "Cliente Alfa")
    _invite_and_accept(sa, "ta@example.com", "tenant_admin", alfa["id"])
    _invite_and_accept(sa, "ta2@example.com", "tenant_admin", alfa["id"])
    _invite_and_accept(sa, "an@example.com", "analyst", alfa["id"])
    ta = new_client(sa.app)
    login(ta, "ta@example.com")
    return alfa, ta


def test_password_only_sign_in(super_admin):
    _, ta = _world(super_admin)
    an = new_client(super_admin.app)
    login(an, "an@example.com")
    uid = _uid(ta, "an@example.com")
    r = ta.put(f"/api/users/{uid}/mfa", json={"required": False})
    assert r.status_code == 200 and r.json()["mfa_required"] is False and r.json()["totp_enabled"] is False
    assert an.get("/api/auth/me").status_code == 401  # signed out everywhere

    fresh = new_client(super_admin.app)
    r = fresh.post("/api/auth/login", json={"email": "an@example.com", "password": PASSWORD})
    assert r.status_code == 200 and r.json()["next_step"] == "done" and r.json()["user"]["email"] == "an@example.com"
    assert fresh.get("/api/auth/me").json()["mfa_required"] is False
    assert fresh.post("/api/auth/login", json={"email": "an@example.com", "password": "wrong-Password-1"}).status_code == 401

    # Back to the authenticator: set up again at next sign-in.
    assert ta.put(f"/api/users/{uid}/mfa", json={"required": True}).json()["mfa_required"] is True
    assert fresh.get("/api/auth/me").status_code == 401
    r = fresh.post("/api/auth/login", json={"email": "an@example.com", "password": PASSWORD})
    assert r.json()["next_step"] == "mfa_enrollment"
    with next(db_module.get_db()) as db:
        actions = set(db.scalars(select(AuditEvent.action).where(AuditEvent.target == "an@example.com")))
    assert {"user.mfa_disabled", "user.mfa_required"} <= actions


def test_tenant_admin_only_on_analysts(super_admin):
    _, ta = _world(super_admin)
    other = _uid(ta, "ta2@example.com")
    assert ta.put(f"/api/users/{other}/mfa", json={"required": False}).status_code == 403
    assert ta.post(f"/api/users/{other}/reset-2fa").status_code == 403
    me = _uid(ta, "ta@example.com")
    assert ta.put(f"/api/users/{me}/mfa", json={"required": False}).status_code == 400
    assert ta.post(f"/api/users/{me}/reset-2fa").status_code == 400
    assert ta.post(f"/api/users/{_uid(ta, 'an@example.com')}/reset-2fa").status_code == 204
    # The super-admin can set a tenant admin to password only.
    assert super_admin.put(f"/api/users/{other}/mfa", json={"required": False}).status_code == 200


def test_never_for_a_super_admin(super_admin):
    _invite_and_accept(super_admin, "root2@example.com", "super_admin")
    uid = _uid(super_admin, "root2@example.com")
    r = super_admin.put(f"/api/users/{uid}/mfa", json={"required": False})
    assert r.status_code == 400 and "super-admin" in r.text


def test_role_change_brings_the_authenticator_back(super_admin):
    alfa, ta = _world(super_admin)
    uid = _uid(ta, "an@example.com")
    assert ta.put(f"/api/users/{uid}/mfa", json={"required": False}).status_code == 200
    r = super_admin.patch(f"/api/users/{uid}", json={"role": "tenant_admin", "tenant_ids": [alfa["id"]]})
    assert r.status_code == 200 and r.json()["mfa_required"] is True
    fresh = new_client(super_admin.app)
    assert fresh.post("/api/auth/login", json={"email": "an@example.com", "password": PASSWORD}).json()["next_step"] == "mfa_enrollment"
