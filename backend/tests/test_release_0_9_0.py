"""0.9.0: documents written in Mentis (drafts, Edit, versions), and a category for every document."""

import json

from sqlalchemy import select

from app.core import db as db_module
from app.models import AuditEvent, DocumentDraft
from app.services import written_docs
from tests import samples
from tests.conftest import run_jobs

CONTENT = "## Scopo\n\nSbloccare l'account di un utente.\n\n## Passi\n\n1. Verificare l'identità con il manager.\n2. Sbloccare l'account in Active Directory."


def _db():
    return next(db_module.get_db())


def _tenant(c, name="Alfa"):
    return c.post("/api/tenants", json={"name": name}).json()


def _write(c, tid, title="Reset password", content=CONTENT, **kw):
    return c.post(f"/api/tenants/{tid}/documents/written", json={"title": title, "content": content, **kw})


def _docs(c, tid):
    return c.get(f"/api/tenants/{tid}/documents").json()


def _text(c, tid, vid):
    return "\n".join(p["text"] for p in c.get(f"/api/tenants/{tid}/documents/versions/{vid}/pages").json())


def test_written_document_is_a_versioned_markdown_document(super_admin):
    t = _tenant(super_admin)
    r = _write(super_admin, t["id"], category="  Accessi ")
    assert r.status_code == 201, r.text
    v1 = r.json()
    assert v1["file_type"] == "md" and v1["version"] == 1 and v1["note"] == "Written in Mentis"
    run_jobs(super_admin)
    [doc] = _docs(super_admin, t["id"])
    assert doc["name"] == "Reset password.md" and doc["authored"] is True and doc["category"] == "Accessi"
    assert doc["active"]["version"] == 1
    text = _text(super_admin, t["id"], v1["id"])
    assert "Reset password" in text and "Active Directory" in text  # the title heads the passages
    recent = super_admin.get(f"/api/tenants/{t['id']}/documents/overview").json()["recent"]
    assert recent[0]["written"] is True  # "Written by", not "Uploaded by"

    base = f"/api/tenants/{t['id']}/documents/{doc['id']}"
    # Edit opens the content as written, without the title heading added on publish.
    w = super_admin.get(f"{base}/written").json()
    assert w == {"title": "Reset password", "category": "Accessi", "content": CONTENT, "version": 1, "next_version": 2, "draft_id": None}

    # Publishing a change is a new version; the earlier one stays and can be restored.
    r = super_admin.post(f"{base}/written", json={"title": "Reset password", "category": "Accessi",
                                                   "content": CONTENT + "\n3. Annotare il ticket.", "note": "Ticket step"})
    assert r.status_code == 201 and r.json()["version"] == 2 and r.json()["note"] == "Ticket step"
    run_jobs(super_admin)
    d = super_admin.get(base).json()
    assert [v["version"] for v in d["versions"]] == [2, 1] and d["versions"][0]["is_active"]
    assert "Annotare il ticket" in super_admin.get(f"{base}/written").json()["content"]
    assert super_admin.post(f"/api/tenants/{t['id']}/documents/versions/{v1['id']}/restore").status_code == 200
    assert super_admin.get(f"{base}/written").json()["content"] == CONTENT  # Edit starts from the version in use

    # Nothing changed: no version.
    r = super_admin.post(f"{base}/written", json={"title": "Reset password", "category": "Accessi", "content": CONTENT})
    assert r.status_code == 409 and "Nothing has changed" in r.json()["detail"]


def test_title_change_renames_and_titles_are_unique(super_admin):
    t = _tenant(super_admin)
    _write(super_admin, t["id"], title="Escalation")
    _write(super_admin, t["id"], title="Contatti", content="Mario Rossi, 085 111 2233.")
    run_jobs(super_admin)
    docs = {d["name"]: d for d in _docs(super_admin, t["id"])}
    base = f"/api/tenants/{t['id']}/documents/{docs['Escalation.md']['id']}"
    r = super_admin.post(f"{base}/written", json={"title": "Contatti", "content": CONTENT + " Rev."})
    assert r.status_code == 409 and "already exists" in r.json()["detail"]
    assert _write(super_admin, t["id"], title="contatti.md", content="Altro.").status_code == 409  # case and ".md" ignored
    r = super_admin.post(f"{base}/written", json={"title": "Escalation P1", "content": CONTENT + " Rev."})
    assert r.status_code == 201
    run_jobs(super_admin)
    assert super_admin.get(base).json()["name"] == "Escalation P1.md"
    # The previous version keeps its own title.
    assert "Escalation P1" in _text(super_admin, t["id"], r.json()["id"])


def test_written_document_changes_only_with_edit(super_admin):
    t = _tenant(super_admin)
    _write(super_admin, t["id"], title="Runbook")
    run_jobs(super_admin)
    files = {"file": ("Runbook.md", b"# Runbook\n\nUploaded text.\n", "application/octet-stream")}
    r = super_admin.post(f"/api/tenants/{t['id']}/documents", files=files)
    assert r.status_code == 422 and "written in Mentis" in r.json()["detail"]
    # An uploaded document is not edited in Mentis.
    up = super_admin.post(f"/api/tenants/{t['id']}/documents", files={"file": ("Note.md", b"# Note\n\nText.\n", "text/markdown")})
    run_jobs(super_admin)
    doc = next(d for d in _docs(super_admin, t["id"]) if d["name"] == "Note.md")
    base = f"/api/tenants/{t['id']}/documents/{doc['id']}"
    assert up.status_code == 201 and doc["authored"] is False
    assert super_admin.get(f"{base}/written").status_code == 422
    assert super_admin.post(f"{base}/written", json={"title": "Note", "content": "x"}).status_code == 422
    assert super_admin.post(f"/api/tenants/{t['id']}/documents/drafts", json={"document_id": doc["id"], "title": "x"}).status_code == 422


def test_empty_or_untitled_is_refused(super_admin):
    t = _tenant(super_admin)
    assert _write(super_admin, t["id"], content="  \n ").status_code == 422
    assert _write(super_admin, t["id"], title=" . ").status_code == 422
    assert _write(super_admin, t["id"], category="x" * 81).status_code == 422
    assert _docs(super_admin, t["id"]) == []


def test_drafts_of_new_and_existing_documents(super_admin):
    t = _tenant(super_admin)
    D = f"/api/tenants/{t['id']}/documents"
    r = super_admin.post(f"{D}/drafts", json={"title": "FAQ VPN", "category": "Rete", "content": "## Domanda", "form": "faq"})
    assert r.status_code == 201
    draft = r.json()
    assert draft["content"] == "## Domanda" and draft["form"] == "faq" and draft["document_id"] is None
    r = super_admin.put(f"{D}/drafts/{draft['id']}", json={"title": "FAQ VPN", "category": "Rete", "content": "## Domanda\n\nRisposta.", "form": "faq"})
    assert r.json()["content"].endswith("Risposta.")
    assert [d["title"] for d in super_admin.get(f"{D}/drafts").json()] == ["FAQ VPN"]
    assert "content" not in super_admin.get(f"{D}/drafts").json()[0] or super_admin.get(f"{D}/drafts").json()[0]["content"] is None
    # A draft is never a document: nothing in the list, nothing in answers.
    assert _docs(super_admin, t["id"]) == []
    # Publishing it removes the draft.
    assert _write(super_admin, t["id"], title="FAQ VPN", content="## Domanda\n\nRisposta.", draft_id=draft["id"]).status_code == 201
    assert super_admin.get(f"{D}/drafts").json() == []
    run_jobs(super_admin)
    [doc] = _docs(super_admin, t["id"])
    # The next version's draft: one per document, Edit opens it.
    r1 = super_admin.post(f"{D}/drafts", json={"document_id": doc["id"], "title": "FAQ VPN", "content": "Bozza 1"})
    r2 = super_admin.post(f"{D}/drafts", json={"document_id": doc["id"], "title": "FAQ VPN", "content": "Bozza 2"})
    assert r1.json()["id"] == r2.json()["id"]
    w = super_admin.get(f"{D}/{doc['id']}/written").json()
    assert w["content"] == "Bozza 2" and w["draft_id"] == r2.json()["id"] and w["version"] == 1
    assert super_admin.get(f"{D}/{doc['id']}").json()["draft_id"] == r2.json()["id"]
    # The version in use does not change until Publish.
    assert _docs(super_admin, t["id"])[0]["versions"] == 1
    assert super_admin.post(f"{D}/{doc['id']}/written", json={"title": "FAQ VPN", "content": "Bozza 2"}).status_code == 201
    assert super_admin.get(f"{D}/drafts").json() == []
    # A published draft's document cannot be the target of a "new document" publish.
    r3 = super_admin.post(f"{D}/drafts", json={"document_id": doc["id"], "title": "FAQ VPN", "content": "x"})
    assert _write(super_admin, t["id"], title="Other", draft_id=r3.json()["id"]).status_code == 409
    # Deleting the document deletes its draft.
    super_admin.delete(f"{D}/{doc['id']}")
    assert super_admin.get(f"{D}/drafts").json() == [] and _db().scalar(select(DocumentDraft)) is None


def test_drafts_stay_in_their_tenant(super_admin):
    a, b = _tenant(super_admin, "Alfa"), _tenant(super_admin, "Beta")
    d = super_admin.post(f"/api/tenants/{a['id']}/documents/drafts", json={"title": "Segreto", "content": "x"}).json()
    for method in ("get", "put", "delete"):
        kw = {"json": {"title": "y"}} if method == "put" else {}
        assert getattr(super_admin, method)(f"/api/tenants/{b['id']}/documents/drafts/{d['id']}", **kw).status_code == 404
    assert super_admin.get(f"/api/tenants/{b['id']}/documents/drafts").json() == []
    r = super_admin.post(f"/api/tenants/{b['id']}/documents/written", json={"title": "T", "content": "x", "draft_id": d["id"]})
    assert r.status_code == 404
    assert super_admin.get(f"/api/tenants/{a['id']}/documents/drafts/{d['id']}").json()["title"] == "Segreto"


def test_category_for_any_document(super_admin):
    t = _tenant(super_admin)
    D = f"/api/tenants/{t['id']}/documents"
    super_admin.post(D, files={"file": ("Runbook.docx", samples.docx(), "application/octet-stream")})
    _write(super_admin, t["id"], title="Accesso VPN", category="Rete")
    run_jobs(super_admin)
    up = next(d for d in _docs(super_admin, t["id"]) if d["name"] == "Runbook.docx")
    assert up["category"] is None
    r = super_admin.patch(f"{D}/{up['id']}/category", json={"category": " Incident‮  response "})
    assert r.status_code == 200 and r.json()["category"] == "Incident response"  # bidi override and spaces gone
    assert super_admin.get(f"{D}/categories").json() == ["Incident response", "Rete"]
    assert super_admin.patch(f"{D}/{up['id']}/category", json={"category": "  "}).json()["category"] is None


def test_approval_rules_apply(super_admin):
    t = _tenant(super_admin)
    super_admin.patch(f"/api/tenants/{t['id']}", json={"settings": {"require_approval": True}})
    v = _write(super_admin, t["id"]).json()
    run_jobs(super_admin)
    v = super_admin.get(f"/api/tenants/{t['id']}/documents/versions/{v['id']}").json()
    assert v["approval"] == "pending" and v["is_active"] is False


def test_logs_never_hold_the_content(super_admin):
    t = _tenant(super_admin)
    D = f"/api/tenants/{t['id']}/documents"
    d = super_admin.post(f"{D}/drafts", json={"title": "Bozza", "content": "Segreto-123 nella bozza"}).json()
    _write(super_admin, t["id"], content="Segreto-456 nel testo", draft_id=d["id"])
    run_jobs(super_admin)
    events = list(_db().scalars(select(AuditEvent)))
    assert {"document.written", "document.draft_saved"} <= {e.action for e in events}
    dump = json.dumps([e.detail for e in events], default=str)
    assert "Segreto-123" not in dump and "Segreto-456" not in dump


def test_markdown_round_trip():
    md = written_docs.to_markdown("Titolo", CONTENT)
    assert md.startswith("# Titolo\n\n") and written_docs.from_markdown("Titolo", md) == CONTENT
    assert written_docs.from_markdown("Altro", "Testo senza titolo\n") == "Testo senza titolo"
    assert written_docs.clean_title("Accesso / VPN.md") == "Accesso - VPN"
    assert written_docs.clean_content("a\r\nb​\x00c") == "a\nbc"
