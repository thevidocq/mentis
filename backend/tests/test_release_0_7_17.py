"""0.7.17: answers written in the background (Prefer: respond-async), with the real step of each."""

import uuid
from datetime import timedelta

from app.api.routes import chats as chat_routes
from app.models import ChatMessage
from app.services import answer_progress
from tests.test_chat import _analyst, _provider, _setup
from tests.test_chat import fake_llm as _fake_llm
from tests.test_indexing import _db

fake_llm = _fake_llm
ASYNC = {"Prefer": "respond-async"}


def _steps(monkeypatch):
    """The steps recorded on the answer, in order."""
    seen: list[str] = []
    real = answer_progress.reporter

    def spy(message_id):
        report = real(message_id)

        def record(stage):
            seen.append(stage)
            report(stage)
        return record
    monkeypatch.setattr(answer_progress, "reporter", spy)
    return seen


def test_an_async_question_gets_202_and_the_answer_is_written_in_the_background(super_admin, fake_llm, monkeypatch):
    _provider(super_admin)
    alfa, _ = _setup(super_admin)
    an = _analyst(super_admin)
    seen = _steps(monkeypatch)
    r = an.post("/api/chats", json={"tenant_id": alfa["id"], "message": "Who handles brute force escalation?"}, headers=ASYNC)
    assert r.status_code == 202, r.text
    assert r.headers["Preference-Applied"] == "respond-async"
    ex = r.json()
    assert ex["answer"]["status"] == "pending" and ex["answer"]["progress"] == "queued" and ex["answer"]["content"] == ""
    assert ex["chat"]["title"] == "Who handles brute force escalation?"
    # The test client runs the background task before returning: the answer is written now.
    a = an.get(f"/api/chats/{ex['chat']['id']}/messages/{ex['answer']['id']}").json()
    assert a["status"] == "ok" and "Mario Rossi" in a["content"] and a["progress"] is None and a["latency_ms"] is not None
    assert seen[0] == "search" and "write" in seen and seen.index("search") < seen.index("write")
    # A follow-up in the same chat, also in the background.
    r2 = an.post(f"/api/chats/{ex['chat']['id']}/messages", json={"message": "and the phone?"}, headers=ASYNC)
    assert r2.status_code == 202
    msgs = an.get(f"/api/chats/{ex['chat']['id']}").json()["messages"]
    assert [m["status"] for m in msgs if m["role"] == "assistant"] == ["ok", "ok"]


def test_without_the_header_the_answer_comes_in_the_response(super_admin, fake_llm):
    _provider(super_admin)
    alfa, _ = _setup(super_admin)
    an = _analyst(super_admin)
    r = an.post("/api/chats", json={"tenant_id": alfa["id"], "message": "Who handles brute force escalation?"})
    assert r.status_code == 201 and r.json()["answer"]["status"] == "ok" and r.json()["answer"]["progress"] is None


def test_a_second_question_waits_for_the_answer_being_written(super_admin, fake_llm, monkeypatch):
    _provider(super_admin)
    alfa, _ = _setup(super_admin)
    an = _analyst(super_admin)
    # The answer is never written (the background task does nothing): it stays pending.
    monkeypatch.setattr(chat_routes, "_answer_in_background", lambda *a, **k: None)
    ex = an.post("/api/chats", json={"tenant_id": alfa["id"], "message": "brute force escalation"}, headers=ASYNC).json()
    chat_id = ex["chat"]["id"]
    r = an.post(f"/api/chats/{chat_id}/messages", json={"message": "and the phone?"}, headers=ASYNC)
    assert r.status_code == 409 and "still writing" in r.json()["detail"]
    # A pending answer is not history for the model, and a shared link does not show it.
    db = _db()
    pending = db.get(ChatMessage, uuid.UUID(ex["answer"]["id"]))
    assert pending.status == "pending"
    # After 15 minutes it was interrupted (a restart): an error, and the chat goes on.
    pending.created_at = pending.created_at - timedelta(minutes=16)
    db.commit()
    db.close()
    a = an.get(f"/api/chats/{chat_id}/messages/{ex['answer']['id']}").json()
    assert a["status"] == "error" and a["content"] == answer_progress.INTERRUPTED
    monkeypatch.undo()
    r = an.post(f"/api/chats/{chat_id}/messages", json={"message": "brute force escalation contact?"})
    assert r.status_code == 200 and r.json()["answer"]["status"] == "ok"


def test_a_pending_answer_is_not_history_nor_shared(super_admin, fake_llm, monkeypatch):
    _provider(super_admin)
    alfa, _ = _setup(super_admin)
    an = _analyst(super_admin)
    first = an.post("/api/chats", json={"tenant_id": alfa["id"], "message": "brute force escalation"}).json()
    chat_id = first["chat"]["id"]
    monkeypatch.setattr(chat_routes, "_answer_in_background", lambda *a, **k: None)
    an.post(f"/api/chats/{chat_id}/messages", json={"message": "Secret pending question"}, headers=ASYNC)
    from app.models import Chat
    from app.services import answer as answering
    db = _db()
    turns = answering._history(db, db.get(Chat, uuid.UUID(chat_id)))
    assert [m.content for m in turns if m.role == "user"] == ["brute force escalation"]
    db.close()
    link = an.post(f"/api/chats/{chat_id}/share").json()["url"]
    token = link.rsplit("/", 1)[-1]
    shared = an.get(f"/api/shared/{token}").json()
    assert "Secret pending question" not in [m["content"] for m in shared["messages"]]
    assert all(m["status"] != "pending" for m in shared["messages"])


def test_an_unexpected_error_in_the_background_ends_as_an_error(super_admin, fake_llm, monkeypatch):
    _provider(super_admin)
    alfa, _ = _setup(super_admin)
    an = _analyst(super_admin)

    def boom(*a, **k):
        raise RuntimeError("broken")
    monkeypatch.setattr(chat_routes.answering, "answer", boom)
    ex = an.post("/api/chats", json={"tenant_id": alfa["id"], "message": "brute force escalation"}, headers=ASYNC).json()
    a = an.get(f"/api/chats/{ex['chat']['id']}/messages/{ex['answer']['id']}").json()
    assert a["status"] == "error" and a["progress"] is None and "broken" not in a["content"]
    logs = super_admin.get("/api/logs?action=chat.error").json()
    items = logs["items"] if isinstance(logs, dict) else logs
    assert any(x["action"] == "chat.error" for x in items)


def test_the_check_and_the_rewrite_are_steps(super_admin, fake_llm, monkeypatch):
    """Hide mode: the check is a step the User sees, and so is writing the answer again."""
    from app.services.answer_check import runner
    seen: list[str] = []
    calls = {"n": 0}

    class R:
        status, blocks, used, live = "ok", None, None, None
    monkeypatch.setattr(runner, "_customer_names", lambda db: [])
    monkeypatch.setattr(runner, "_with_documents", lambda names, r: names)
    monkeypatch.setattr(runner, "_tenant", lambda db, chat: None)
    monkeypatch.setattr(runner, "_mode", lambda db, chat, t: "hide")
    monkeypatch.setattr(runner, "_checker", lambda *a: {})
    monkeypatch.setattr(runner, "_checker_ref", lambda cfg: None)
    monkeypatch.setattr(runner, "documented_names", lambda db, chat, r, l1: [{"level": [1], "kind": "value", "text": "x"}] if calls["n"] == 0 else [])
    monkeypatch.setattr(runner, "question_values", lambda r, l1: l1)
    monkeypatch.setattr(runner, "_run_level1", lambda r: [])
    monkeypatch.setattr(runner, "_run_level2", lambda cfg, r: ([], "ok", None))
    monkeypatch.setattr(runner, "_log_check", lambda *a, **k: None)
    monkeypatch.setattr(runner, "_problem", lambda i: "x")

    def regenerate(problems):
        calls["n"] += 1
        return R()
    runner.before_save(None, None, "q", True, R(), regenerate, progress=seen.append)
    assert seen == ["check", "rewrite"]


def test_the_steps_are_the_ones_the_browser_knows():
    """Each step has a text in the chat (frontend MessageView progressText)."""
    import pathlib
    view = (pathlib.Path(__file__).resolve().parents[2] / "frontend/src/pages/chat/MessageView.tsx").read_text()
    for stage in answer_progress.STAGES:
        if stage != "search":  # the default text
            assert f'case "{stage}"' in view, stage
