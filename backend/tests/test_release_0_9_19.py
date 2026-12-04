"""0.9.19: search planning mode (automatic, always, off) and a shorter view of each passage for the planner."""

from app.services import answer, search_plan, search_settings
from tests.test_access import _user, _world


def _mode(monkeypatch, platform: str):
    monkeypatch.setattr(search_settings, "get", lambda db: {"chat_passages": 8, "reranker_candidates": 30, "planner_mode": platform})


def test_automatic_runs_the_planner_only_when_the_first_search_is_not_conclusive(monkeypatch):
    _mode(monkeypatch, "automatic")
    sure = {"reranker": {"state": "ok", "best": [0.93, 0.4]}}
    assert answer._plan_needed(None, {}, sure) is False and sure["planner"] == {"mode": "automatic", "best": 0.93, "run": False}
    assert answer._plan_needed(None, {}, {"reranker": {"state": "ok", "best": [0.55]}}) is True
    assert answer._plan_needed(None, {}, {"reranker": {"state": "off"}}) is True  # no reranker: as before


def test_always_and_off_and_the_customer_s_own_mode(monkeypatch):
    _mode(monkeypatch, "automatic")
    sure = {"reranker": {"state": "ok", "best": [0.99]}}
    assert answer._plan_needed(None, {"planner_mode": "always"}, dict(sure)) is True
    assert answer._plan_needed(None, {"planner_mode": "off"}, {"reranker": {"state": "off"}}) is False
    _mode(monkeypatch, "off")
    assert answer._plan_needed(None, {}, {}) is False


def test_the_planner_reads_the_lines_about_the_question():
    rows = "\n".join(f"| VLX-H{i:02d} | 10.0.0.{i} | role number {i} |" for i in range(80))
    text = f"| Host | IP | Role |\n{rows}\n| NTR-DC01 | 10.9.9.9 | Domain Controller |"
    e = search_plan.excerpt(text, "Che EDR ha NTR-DC01?")
    assert len(e) <= search_plan.PASSAGE_CHARS and e.startswith("| Host |") and "NTR-DC01" in e
    assert search_plan.excerpt("short", "x") == "short"


def test_super_admin_sets_the_platform_mode(super_admin):
    r = super_admin.put("/api/platform/search", json={"chat_passages": 12, "reranker_candidates": 40, "planner_mode": "always"})
    assert r.status_code == 200 and r.json()["planner_mode"] == "always"
    # Saving the other values keeps the mode.
    assert super_admin.put("/api/platform/search", json={"chat_passages": 10, "reranker_candidates": 40}).json()["planner_mode"] == "always"
    assert super_admin.put("/api/platform/search", json={"chat_passages": 10, "reranker_candidates": 40, "planner_mode": "never"}).status_code == 422


def test_the_customer_mode_is_locked_with_the_models(super_admin):
    alfa, _, _ = _world(super_admin)
    ta = _user(super_admin, "ta@example.com", "tenant_admin", tenant_ids=[alfa["id"]])
    got = ta.get(f"/api/tenants/{alfa['id']}/llm").json()
    assert got["planner_mode"] is None and got["planner_mode_default"] == "automatic"
    assert ta.put(f"/api/tenants/{alfa['id']}/llm", json={"planner_mode": "off"}).json()["planner_mode"] == "off"
    super_admin.patch(f"/api/tenants/{alfa['id']}", json={"settings": {"admin_can_set_llm": False}})
    assert ta.put(f"/api/tenants/{alfa['id']}/llm", json={"planner_mode": "always"}).status_code == 403
    assert ta.put(f"/api/tenants/{alfa['id']}/llm", json={"answer_check": "hide"}).status_code == 200  # still allowed
    assert super_admin.put(f"/api/tenants/{alfa['id']}/llm", json={"planner_mode": None}).json()["planner_mode"] is None
