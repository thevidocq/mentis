"""Approving or rejecting several waiting versions at once: the same rules as one at a time."""

from tests.conftest import run_jobs
from tests.test_access import _user
from tests.test_indexing import _docx, _tenant, _upload


def _waiting(c, tenant_id, names, jobs):
    """Versions uploaded by `c`, read by the worker of the test client `jobs`, waiting for approval."""
    jobs.patch(f"/api/tenants/{tenant_id}", json={"settings": {"require_approval": True}})
    out = [_upload(c, tenant_id, n, _docx(f"{n} procedure")) for n in names]
    run_jobs(jobs)
    return out


def test_bulk_approve_and_reject(super_admin):
    alfa = _tenant(super_admin, "Alfa")
    ta = _user(super_admin, "ta@example.com", "tenant_admin", tenant_ids=[alfa["id"]])
    a1, a2, a3 = _waiting(ta, alfa["id"], ["A1.docx", "A2.docx", "A3.docx"], super_admin)
    base = f"/api/tenants/{alfa['id']}/documents/versions"
    r = ta.post(f"{base}/bulk", json={"action": "approve", "version_ids": [a1["id"], a2["id"], a1["id"]]})
    assert r.status_code == 200, r.text
    assert set(r.json()["done"]) == {a1["id"], a2["id"]} and r.json()["failed"] == []
    # Already approved: reported with its reason, the others still done.
    r = ta.post(f"{base}/bulk", json={"action": "reject", "version_ids": [a1["id"], a3["id"]]}).json()
    assert r["done"] == [a3["id"]] and r["failed"][0]["document"] == "A1.docx" and "not waiting" in r["failed"][0]["error"]
    docs = {d["name"]: d for d in ta.get(f"/api/tenants/{alfa['id']}/documents").json()}
    assert docs["A1.docx"]["active"] and docs["A2.docx"]["active"] and not docs["A3.docx"]["active"]
    logs = super_admin.get("/api/logs", params={"action": "document.version_approved"}).json()["items"]
    assert {e["target"] for e in logs} >= {"A1.docx", "A2.docx"}  # one audit entry per version
    assert ta.post(f"{base}/bulk", json={"action": "delete", "version_ids": [a1["id"]]}).status_code == 422
    assert ta.post(f"{base}/bulk", json={"action": "approve", "version_ids": []}).status_code == 422


def test_bulk_keeps_approval_by_another_and_isolation(super_admin):
    alfa = _tenant(super_admin, "Alfa")
    beta = _tenant(super_admin, "Beta")
    ta = _user(super_admin, "ta@example.com", "tenant_admin", tenant_ids=[alfa["id"]])
    tb = _user(super_admin, "tb@example.com", "tenant_admin", tenant_ids=[beta["id"]])
    super_admin.patch(f"/api/tenants/{alfa['id']}", json={"settings": {"approval_by_another": True}})
    (mine,) = _waiting(ta, alfa["id"], ["Mine.docx"], super_admin)
    (theirs,) = _waiting(tb, beta["id"], ["Theirs.docx"], super_admin)
    r = ta.post(f"/api/tenants/{alfa['id']}/documents/versions/bulk",
                json={"action": "approve", "version_ids": [mine["id"], theirs["id"]]}).json()
    assert r["done"] == []
    errors = {f["version_id"]: f for f in r["failed"]}
    assert "someone other" in errors[mine["id"]]["error"].lower() or "another" in errors[mine["id"]]["error"].lower()
    # Another customer's version: not found, nothing about it revealed.
    assert errors[theirs["id"]]["document"] is None and errors[theirs["id"]]["error"] == "Version not found."
    assert tb.get(f"/api/tenants/{beta['id']}/documents").json()[0]["latest"]["approval"] == "pending"
    assert ta.post(f"/api/tenants/{beta['id']}/documents/versions/bulk",
                   json={"action": "approve", "version_ids": [theirs["id"]]}).status_code == 404
