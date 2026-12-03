"""0.9.1: fixes found testing 0.9.0 on the lab."""

from tests.conftest import run_jobs

CONTENT = "## Steps\n\n1. Call the on-call analyst."


def _tenant(c):
    return c.post("/api/tenants", json={"name": "Alfa"}).json()


def test_publish_number_after_a_restore_is_the_highest_plus_one(super_admin):
    # The editor showed "Publish v2" with v1 restored while publishing made v3.
    t = _tenant(super_admin)
    D = f"/api/tenants/{t['id']}/documents"
    v1 = super_admin.post(f"{D}/written", json={"title": "Runbook", "content": CONTENT}).json()
    run_jobs(super_admin)
    doc = super_admin.get(D).json()[0]
    super_admin.post(f"{D}/{doc['id']}/written", json={"title": "Runbook", "content": CONTENT + " Then the CISO."})
    run_jobs(super_admin)
    assert super_admin.get(f"{D}/{doc['id']}/written").json()["next_version"] == 3
    assert super_admin.post(f"{D}/versions/{v1['id']}/restore").status_code == 200
    w = super_admin.get(f"{D}/{doc['id']}/written").json()
    assert w["version"] == 1 and w["next_version"] == 3  # starts from v1, publishes v3
    r = super_admin.post(f"{D}/{doc['id']}/written", json={"title": "Runbook", "content": CONTENT + " Then the SOC lead."})
    assert r.json()["version"] == 3


def test_overview_names_a_written_document_by_its_title(super_admin):
    # The overview showed "Runbook.md" while the list shows "Runbook".
    t = _tenant(super_admin)
    D = f"/api/tenants/{t['id']}/documents"
    super_admin.post(f"{D}/written", json={"title": "Runbook", "content": CONTENT})
    run_jobs(super_admin)
    o = super_admin.get(f"{D}/overview").json()
    assert o["recent"][0]["document"] == "Runbook" and o["last_indexed"]["document"] == "Runbook"
