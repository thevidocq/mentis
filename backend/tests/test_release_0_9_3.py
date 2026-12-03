"""0.9.3: security pass — links in written documents limited to safe schemes, drafts bounded."""

import pytest

from app.services import written_docs
from tests.conftest import run_jobs


@pytest.mark.parametrize("raw, kept", [
    ("[d](javascript:alert(4))", "d"),
    ("[e](JaVaScRiPt:alert(5))", "e"),
    ("[f](data:text/html,<script>alert(6)</script>)", "f"),
    ("[g](&#106;avascript:alert(7))", "g"),               # entity, as a browser decodes it
    ("[h](java&#9;script:x)", "h"),                        # a tab inside the scheme
    ("[o](<javascript:x>)", "o"),
    ("![m](javascript:x)", "m"),
    ("[p](vbscript:x)", "p"),
    ("[q](file:///etc/passwd)", "q"),
    ("[a [nested] b](javascript:x)", "a [nested] b"),
    ("[x [y](javascript:1)](javascript:2)", "x y"),
    ("<javascript:alert(1)>", "javascript"),
    ("[ref]: javascript:alert(1)", "[ref]: #"),
])
def test_unsafe_links_keep_only_their_text(raw, kept):
    assert written_docs.strip_unsafe_links(raw) == kept


@pytest.mark.parametrize("raw", [
    '[i](https://en.wikipedia.org/wiki/Foo_(bar) "t")', "[j](mailto:soc@example.com)", "[k](#anchor)",
    "[l](docs/page)", "<https://ok.example>", "[ref2]: https://ok.example", "Plain text with javascript: in it.",
])
def test_safe_links_and_text_are_unchanged(raw):
    assert written_docs.strip_unsafe_links(raw) == raw


def test_published_and_draft_content_hold_no_unsafe_link(super_admin):
    t = super_admin.post("/api/tenants", json={"name": "Alfa"}).json()
    D = f"/api/tenants/{t['id']}/documents"
    body = "Open [the portal](https://portal.example.com) or [this](javascript:fetch('//evil'))."
    d = super_admin.post(f"{D}/drafts", json={"title": "Draft", "content": body}).json()
    assert "javascript" not in d["content"] and "[the portal](https://portal.example.com)" in d["content"]
    v = super_admin.post(f"{D}/written", json={"title": "Portal", "content": body}).json()
    run_jobs(super_admin)
    doc = super_admin.get(D).json()[0]
    assert "javascript" not in super_admin.get(f"{D}/{doc['id']}/written").json()["content"]
    original = super_admin.get(f"{D}/versions/{v['id']}/original").content.decode()
    assert "javascript" not in original and "https://portal.example.com" in original


def test_drafts_are_bounded_per_customer(super_admin, monkeypatch):
    monkeypatch.setattr(written_docs, "MAX_DRAFTS", 2)
    t = super_admin.post("/api/tenants", json={"name": "Alfa"}).json()
    D = f"/api/tenants/{t['id']}/documents/drafts"
    assert super_admin.post(D, json={"title": "1"}).status_code == 201
    assert super_admin.post(D, json={"title": "2"}).status_code == 201
    r = super_admin.post(D, json={"title": "3"})
    assert r.status_code == 409 and "2 drafts" in r.json()["detail"]
