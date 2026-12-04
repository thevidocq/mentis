"""0.9.9: search settings in the interface (passages per answer up to 50, reranker candidates),
and what a model is used for fixed once it is added."""

from app.services import search_settings
from tests.test_chat import _provider, fake_llm  # noqa: F401 - fixture
from tests.test_indexing import _db


def _tenant(c):
    return c.post("/api/tenants", json={"name": "Alfa"}).json()


def test_search_settings_default_to_the_environment_and_are_saved(super_admin):
    r = super_admin.get("/api/platform/search").json()
    assert (r["chat_passages"], r["reranker_candidates"]) == (8, 30)
    assert r["chat_passages_range"] == [3, 50]
    r = super_admin.put("/api/platform/search", json={"chat_passages": 20, "reranker_candidates": 60})
    assert r.status_code == 200 and r.json()["chat_passages"] == 20
    assert super_admin.get("/api/platform/search").json()["reranker_candidates"] == 60
    # the platform value is what a customer without its own setting shows as its default
    t = _tenant(super_admin)
    assert super_admin.get(f"/api/tenants/{t['id']}").json()["chat_passages_default"] == 20


def test_search_settings_are_checked(super_admin):
    for body in ({"chat_passages": 51, "reranker_candidates": 60}, {"chat_passages": 2, "reranker_candidates": 60},
                 {"chat_passages": 8, "reranker_candidates": 9}, {"chat_passages": 8, "reranker_candidates": 201}):
        assert super_admin.put("/api/platform/search", json=body).status_code == 422


def test_a_customer_reads_up_to_50_passages(super_admin):
    t = _tenant(super_admin)
    assert super_admin.patch(f"/api/tenants/{t['id']}", json={"settings": {"chat_passages": 50}}).status_code == 200
    assert super_admin.patch(f"/api/tenants/{t['id']}", json={"settings": {"chat_passages": 51}}).status_code == 422


def test_the_reranker_reads_at_least_the_passages_kept(super_admin):
    super_admin.put("/api/platform/search", json={"chat_passages": 8, "reranker_candidates": 30})
    db = _db()
    assert search_settings.reranker_reads(db, 20) == 30
    assert search_settings.reranker_reads(db, 50) == 50


def test_config_export_carries_the_search_settings(super_admin):
    super_admin.put("/api/platform/search", json={"chat_passages": 12, "reranker_candidates": 40})
    export = super_admin.get("/api/platform/config/export").json()
    assert export["platform"]["search"] == {"chat_passages": 12, "reranker_candidates": 40, "planner_mode": "automatic"}  # planner_mode since 0.9.19


def test_an_edit_never_changes_what_a_model_is_used_for(super_admin, fake_llm):  # noqa: F811
    p = _provider(super_admin)
    assert p["role"] == "answers"
    body = {k: p[k] for k in ("name", "kind", "base_url", "model", "options")} | {"role": "checker"}
    assert super_admin.put(f"/api/llm/providers/{p['id']}", json=body).status_code == 200
    again = next(x for x in super_admin.get("/api/llm/providers").json() if x["id"] == p["id"])
    assert again["role"] == "answers"
