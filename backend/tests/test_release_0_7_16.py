"""0.7.16, from the second assessment (User and Super Admin)."""

from app.core.config import get_settings
from app.services import reranker
from tests.test_chat import _analyst
from tests.test_indexing import _tenant


def test_a_user_gets_only_the_name_of_its_customers(super_admin):
    """A User received each customer's settings (answer check, approval, models) and its user count."""
    t = _tenant(super_admin, "Customer #1")
    super_admin.patch(f"/api/tenants/{t['id']}", json={"settings": {"answer_check": "hide"}})
    an = _analyst(super_admin)
    listed = an.get("/api/tenants").json()
    mine = next(x for x in listed if x["id"] == t["id"])
    assert mine["name"] == "Customer #1" and mine["settings"] == {} and mine["users"] == 0
    one = an.get(f"/api/tenants/{t['id']}").json()
    assert one["settings"] == {} and one["users"] == 0
    # Those who administer it still see everything.
    admin_view = next(x for x in super_admin.get("/api/tenants").json() if x["id"] == t["id"])
    assert admin_view["settings"] and admin_view["users"] >= 1


def test_the_reranker_is_on_the_status_page(super_admin, monkeypatch):
    monkeypatch.setattr(get_settings(), "reranker_url", "http://reranker")
    monkeypatch.setattr(reranker, "info", lambda: {"enabled": True, "reachable": True, "model": "BAAI/bge-reranker-v2-m3", "candidates": 12})
    rows = {s["name"]: s for s in super_admin.get("/api/platform/status").json()["services"]}
    assert rows["Reranker"]["state"] == "ok" and rows["Reranker"]["detail"] == "BAAI/bge-reranker-v2-m3 · 12 passages"
    monkeypatch.setattr(reranker, "info", lambda: {"enabled": True, "reachable": False, "model": None, "candidates": 12})
    rows = {s["name"]: s for s in super_admin.get("/api/platform/status").json()["services"]}
    assert rows["Reranker"]["state"] == "degraded" and "hybrid search order" in rows["Reranker"]["detail"]
    monkeypatch.setattr(reranker, "info", lambda: {"enabled": False})
    assert "Reranker" not in {s["name"] for s in super_admin.get("/api/platform/status").json()["services"]}
