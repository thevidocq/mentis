"""Regression tests for the usage campaign on 0.6.3 (simulated operators, content managers, analysts
and accuracy runs in the lab; docs/security/review-v0.6.2.md, U-1..U-20)."""

import io
import json

import pytest
from openpyxl import Workbook

from app.ingestion import parse
from app.ingestion.types import ParseLimits
from app.services import answer_check
from app.services.answer import _GREETING, not_found_text
from app.services.answer_check import values
from app.services.answer_check.__init__ import level1
from tests.conftest import run_jobs
from tests.test_chat import _provider, fake_llm  # noqa: F401 - fixture
from tests.test_indexing import _docx, _tenant, _upload

SLA = "Critical P1 incidents: the SOC never closes a P1 incident without written approval from the CISO. High P2 incidents are escalated within 2 hours."
ACK = "P1: acknowledge within 15 minutes, escalate within 30 minutes. P3 medium: within 1 business day."
ROTA = "| Role | Name | Phone |\n|---|---|---|\n| Primary | Laura Bianchi | +39 02 4455 6677 |\n| Backup | Marco Verdi | +39 02 4455 6690 |"
IOC = "C2 domain is aurora-payroll-update.shop. Block 185.220.101.47 on port 443."


def _check(answer, passage):
    return [(i["text"], i.get("expected")) for i in values.check(answer, {1: passage}, [passage])]


@pytest.mark.parametrize("answer,passage,flag", [
    ("The SOC never closes a P2 incident without written approval from the CISO", SLA, ("P2", "P1")),
    ("P1 incidents must be acknowledged within 30 minutes", ACK, ("30 minutes", "15 minutes")),
    ("Call Laura Bianchi at +39 02 4455 6690", ROTA, ("+39 02 4455 6690", "+39 02 4455 6677")),
    ("P3 medium incidents within 2 business days", ACK, ("2 business days", None)),
    ("Block aurora-payroll-updates.shop", IOC, ("aurora-payroll-updates.shop", "aurora-payroll-update.shop")),
])
def test_a_value_of_another_fact_is_flagged(answer, passage, flag):
    assert _check(answer, passage) == [flag]


@pytest.mark.parametrize("answer,passage", [
    ("The SOC never closes a P1 incident without written approval from the CISO", SLA),
    ("High P2 incidents are escalated within 2 hours", SLA),
    ("P1: escalate within 30 minutes", ACK),
    ("P3 medium incidents within 1 business day", ACK),
    ("Backup Marco Verdi +39 02 4455 6690", ROTA),
    ("Block 185.220.101.47:443", IOC),
    ("Read report.pdf with node.js", IOC),
])
def test_the_right_value_in_its_place_is_not_flagged(answer, passage):
    assert _check(answer, passage) == []


def test_the_sentence_saying_what_is_not_covered_needs_no_citation():
    p = {1: "High incidents within 2 hours."}
    assert level1("High incidents within 2 hours [1]. The documentation does not cover medium incidents.", [{"n": 1}], p) == []
    assert level1("Entro 2 ore [1]. La documentazione non indica i tempi degli incidenti medi.", [{"n": 1}], p) == []
    assert level1("High within 2 hours [1]. Then reboot every domain controller in the network.", [{"n": 1}], p)


def test_an_unchecked_answer_goes_back_with_a_note():
    assert "not been checked" in answer_check.history_note({"level2": "pending", "issues": []})
    assert "not been checked" in answer_check.history_note({"level2": "unavailable", "issues": []})
    assert answer_check.history_note({"level2": "ok", "issues": []}) == ""


def _xlsx(hidden: bool) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Rota"
    ws.append(["SOC on-call rota Q4"])
    ws.append([])
    ws.append(["Name", "Phone"])
    ws.append(["Laura Bianchi", "+39 02 4455 6677"])
    old = wb.create_sheet("Old_2025")
    old.append(["Name", "Phone"])
    old.append(["Mario Vecchi", "+39 340 000 0000"])
    old.sheet_state = "hidden" if hidden else "visible"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def test_hidden_sheets_are_left_out_unless_the_setting_is_on_and_a_title_over_a_blank_row_is_a_caption():
    r = parse(_xlsx(True), "xlsx", ParseLimits())
    rota, old = r.pages
    assert rota.text.startswith("## SOC on-call rota Q4") and "| Name | Phone |" in rota.text
    assert old.text == "" and "hidden_sheet" in old.flags and any("Old_2025 is hidden" in w for w in r.warnings)
    r = parse(_xlsx(True), "xlsx", ParseLimits(read_hidden_sheets=True))
    assert "Mario Vecchi" in r.pages[1].text


def test_an_empty_page_is_not_an_ocr_page():
    from app.ingestion.types import ExtractedPage, ParseResult

    pages = [ExtractedPage(1, "page", "1", "", method="ocr"), ExtractedPage(2, "slide", "2", "Text in image: x", ocr_confidence=0.9)]
    assert ParseResult(pages).stats()["ocr_pages"] == 1


def test_the_old_name_of_a_renamed_document_is_refused(super_admin):
    t = _tenant(super_admin, "Alfa")
    v = _upload(super_admin, t["id"], "Matrix.docx", _docx("Call Mario Rossi on 111."))
    run_jobs(super_admin)
    doc = super_admin.get(f"/api/tenants/{t['id']}/documents").json()[0]
    assert super_admin.patch(f"/api/tenants/{t['id']}/documents/{doc['id']}", json={"name": "Escalation.docx"}).status_code == 200
    r = super_admin.post(f"/api/tenants/{t['id']}/documents",
                         files={"file": ("Matrix.docx", _docx("Call Anna on 222."),
                                         "application/vnd.openxmlformats-officedocument.wordprocessingml.document")})
    assert r.status_code == 409 and "renamed to Escalation.docx" in r.json()["detail"]
    assert super_admin.post(f"/api/tenants/{t['id']}/documents/versions/{v['id']}/restore").status_code == 409


def test_not_found_is_always_the_standard_text_and_greetings_are_explained():
    assert _GREETING.fullmatch("hi there") and _GREETING.fullmatch("Ciao, buongiorno") and not _GREETING.fullmatch("hi, phishing?")
    assert not_found_text("Alfa") == "Not found in the documentation of Alfa. No document in use covers this question."


def test_import_refuses_a_checker_as_the_answer_model(super_admin):
    _provider(super_admin, name="Checker", role="checker")
    data = {"format": "mentis-config/1", "llm_providers": [], "platform": {},
            "tenants": [{"name": "Imported", "status": "active", "settings": {}, "llm": "Checker"}]}
    r = super_admin.post("/api/platform/config/import?apply=false", files={"file": ("c.json", json.dumps(data).encode())})
    assert r.status_code == 422 and "not a model for answers" in r.json()["detail"]


def test_users_list_says_who_manages_the_general_knowledge_base(super_admin):
    from tests.test_access import _user

    gkb = next(t for t in super_admin.get("/api/tenants").json() if t.get("is_global") or t["name"] == "General Knowledge Base")
    _user(super_admin, "kb@example.com", "tenant_admin", tenant_ids=[gkb["id"]])
    row = next(u for u in super_admin.get("/api/users").json() if u["email"] == "kb@example.com")
    assert row["can_manage_general"] is True


def test_a_deleted_document_says_removed_not_hidden(super_admin, fake_llm):  # noqa: F811
    from app.services import chat_visibility
    from tests.test_retrieval_review import _delete_doc, _world

    beta, an = _world(super_admin)
    ex = an.post("/api/chats", json={"tenant_id": beta["id"], "message": "brute force attacks vault password"}).json()
    _delete_doc()
    got = an.get(f"/api/chats/{ex['chat']['id']}").json()["messages"][1]["content"]
    assert got == chat_visibility.REMOVED


RUNBOOK = ("Isolate a workstation with Defender:\n\n```\nInvoke-MdeIsolation -DeviceName WS-042 -IsolationType Selective\n```\n\n"
           "Do not isolate Aurora domain controllers; escalate them to the infrastructure team instead.")
ROTA_TABLE = "| Week | Primary | Backup |\n|---|---|---|\n| 48 | Laura Bianchi | Marco Verdi |\n| 49 | Marco Verdi | Giulia Neri |"


@pytest.mark.parametrize("answer,passage,expect", [
    ("Run [1]:\n\n```\nInvoke-MdeIsolation -DeviceName WS-042 -IsolationType Selective -Force\n```", RUNBOOK, "-Force"),
    ("Run [1]:\n\n```\nInvoke-MdeIsolation -DeviceName WS-042 -IsolationType Full\n```", RUNBOOK, "Full"),
    ("1. Isolate the Aurora domain controllers too [1].", RUNBOOK, "Isolate the Aurora domain controllers too"),
    ("Yes, the SOC closes a P1 incident without written approval from the CISO [1].", SLA, "Yes, the SOC closes a P1 incident"),
    ("Rota [1]:\n\n| Week | Primary | Backup |\n|---|---|---|\n| 49 | Giulia Neri | Marco Verdi |", ROTA_TABLE, "Giulia Neri"),
    ("Escalate [1].\n\nReboot the host.", RUNBOOK, "Reboot the host"),
])
def test_commands_negations_and_table_roles_are_checked_without_a_model(answer, passage, expect):
    texts = [i["text"] for i in level1(answer, [{"n": 1}], {1: passage})]
    assert any(t.startswith(expect) for t in texts), texts


@pytest.mark.parametrize("answer,passage", [
    ("Run [1]:\n\n```\nInvoke-MdeIsolation -DeviceName WS-042 -IsolationType Selective\n```", RUNBOOK),
    ("Do not isolate the Aurora domain controllers [1].", RUNBOOK),
    ("The SOC never closes a P1 incident without written approval from the CISO [1].", SLA),
    ("Rota [1]:\n\n| Week | Primary | Backup |\n|---|---|---|\n| 49 | Marco Verdi | Giulia Neri |", ROTA_TABLE),
    ("For Aurora: escalation [1].", RUNBOOK),
])
def test_the_same_commands_negations_and_roles_pass(answer, passage):
    assert level1(answer, [{"n": 1}], {1: passage}) == []
