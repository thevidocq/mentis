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


# --- Everything is logged: the retrieval trace and the log reference ---------------------------

import ast  # noqa: E402
import json  # noqa: E402
import pathlib  # noqa: E402
import uuid  # noqa: E402

from app.services import retrieval  # noqa: E402
from tests.conftest import run_jobs  # noqa: E402
from tests.test_answer_check import _ask  # noqa: E402
from tests.test_chat import _provider  # noqa: E402
from tests.test_chat import fake_llm as _fake_llm  # noqa: E402
from tests.test_indexing import _db, _docx, _upload  # noqa: E402

fake_llm = _fake_llm
SECRET_WORDS = "Escalate brute force attacks to Mario Rossi phone 111"


def _customer(sa):
    t = _tenant(sa, "Customer #2")
    _upload(sa, t["id"], "Escalation.docx", _docx(SECRET_WORDS))
    _upload(sa, t["id"], "Other.docx", _docx("Firewall changes need the CAB approval every Tuesday"))
    run_jobs(sa)
    return t


def test_the_search_leaves_a_trace_without_text(super_admin):
    t = _customer(super_admin)
    trace: dict = {}
    found = retrieval.search_tenants(_db(), [uuid.UUID(t["id"])], "Who handles brute force?", limit=3, trace=trace)
    for key in ("queries", "tenants", "tenants_searched", "embed_ms", "by_meaning", "by_words", "by_both", "fused",
                "search_ms", "reranker", "chosen_by", "chosen", "linked", "completed", "passages", "total_ms", "list"):
        assert key in trace, key
    assert trace["passages"] == len(found) == len(trace["list"])
    assert trace["reranker"]["state"] in ("off", "ok", "failed", "nothing to read")
    first = trace["list"][0]
    assert set(first) == {"n", "document", "version", "page", "section", "tenant", "general", "meaning", "words",
                          "rerank", "linked", "chunk_id"}
    assert "Mario Rossi" not in json.dumps(trace)  # metadata only, never a passage's text


def test_the_reranker_state_is_traced(super_admin, monkeypatch):
    from app.core.config import get_settings
    from app.services import reranker as rr

    t = _customer(super_admin)
    monkeypatch.setattr(get_settings(), "reranker_url", "http://reranker")
    monkeypatch.setattr(rr, "rerank", lambda q, texts: None)  # a timeout
    trace: dict = {}
    retrieval.search_tenants(_db(), [uuid.UUID(t["id"])], "Who handles brute force?", limit=3, trace=trace)
    assert trace["reranker"]["state"] == "failed" and trace["reranker"]["read"] >= 1
    monkeypatch.setattr(rr, "rerank", lambda q, texts: [0.9 - i * 0.1 for i in range(len(texts))])
    trace = {}
    retrieval.search_tenants(_db(), [uuid.UUID(t["id"])], "Who handles brute force?", limit=3, trace=trace)
    assert trace["reranker"]["state"] == "ok" and trace["reranker"]["best"][0] == 0.9


def test_every_answer_writes_its_retrieval_event(super_admin, fake_llm):
    _provider(super_admin)
    t = _customer(super_admin)
    from tests.test_chat import _analyst

    an = _analyst(super_admin)
    _ask(an, t["id"], "Who handles brute force?")
    retrieved = super_admin.get("/api/logs", params={"action": "chat.retrieved"}).json()["items"]
    answered = super_admin.get("/api/logs", params={"action": "chat.answered"}).json()["items"]
    assert retrieved and answered
    r, a = retrieved[0]["detail"], answered[0]["detail"]
    assert r["message_id"] == a["message_id"] and retrieved[0]["target"] == answered[0]["target"]
    assert retrieved[0]["kind"] == "system" and r["list"] and r["passages"] == a["passages"]
    assert "language" in a and "answer_ms" in a
    everything = json.dumps(super_admin.get("/api/logs").json())
    assert "Who handles brute force" not in everything and "Mario Rossi" not in everything
    checked = super_admin.get("/api/logs", params={"action": "chat.checked"}).json()["items"][0]["detail"]
    for key in ("kinds", "soft", "documented_names", "from_question", "rewritten"):
        assert key in checked


def _actions_in_code() -> set[str]:
    out: set[str] = set()
    for f in pathlib.Path(__file__).resolve().parents[1].joinpath("app").rglob("*.py"):
        for n in ast.walk(ast.parse(f.read_text())):
            if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", None)) == "log_event" and len(n.args) >= 2:
                arg = n.args[1]
                out |= {c.value for c in ast.walk(arg) if isinstance(c, ast.Constant) and isinstance(c.value, str)
                        and "." in c.value and " " not in c.value}
    return out


def test_every_log_event_is_in_the_log_reference():
    """The Log reference in the Super Admin guide documents every action the code writes."""
    ref = pathlib.Path(__file__).resolve().parents[2].joinpath("frontend/src/help/super-admin/14-log-reference.md").read_text()
    actions = _actions_in_code() | {"document.version_approved", "document.version_restored"}  # built with f"…{action}d"
    actions.discard("document.version_")
    missing = sorted(a for a in actions if f"`{a}`" not in ref)
    assert not missing, f"not in the Log reference: {missing}"
    assert len(actions) > 80


def test_a_correction_of_an_earlier_answer_is_judged_on_its_facts():
    """"La mia risposta precedente indicava solo Elena Russo, ma t3_contatti_turni.docx riporta Giulia
    Marino" was rejected: the passages do not mention the earlier answer (phone, 2 Dec)."""
    from app.services.answer_check import judge

    assert "corrects or mentions an earlier answer of this conversation" in judge.SYSTEM
