"""Bugs found by the 1 Dec chat test (66 questions on Customer #2, test documents t3_*)."""

import uuid

from app.models import ChatMessage
from app.services import answer_check, retrieval
from app.services import answer_format as fmt
from app.services.answer import _retrieval_query
from app.services.answer_check import units
from tests.conftest import run_jobs
from tests.test_indexing import _ask, _db, _tenant, _upload

CONTACTS = ("# Contacts\n\nCustomer contacts.\n\n## Customer referents\n\n| Role | Name | Phone |\n|---|---|---|\n"
            "| CISO | Laura Bianchi | +39 02 5550 1101 |\n\n## SOC shifts\n\nThe night shift is covered by one analyst on call.\n\n"
            "## Weekends\n\nAt weekends the Service Manager is not on call: for a P1 call the CISO directly.\n")


def test_short_document_comes_whole(super_admin):
    """"P1 on Saturday: who do I call?" found only the weekend rule and answered "the documentation
    does not give the CISO's number", which the contacts table of the same short document gives."""
    t = _tenant(super_admin, "Nordica")
    _upload(super_admin, t["id"], "contacts.md", CONTACTS.encode())
    run_jobs(super_admin)
    hits = retrieval.search_tenants(_db(), [uuid.UUID(t["id"])], "weekend P1 Service Manager not on call", limit=1)
    assert len(hits) > 1  # the document has several passages; the search found one
    texts = " ".join(h.text for h in hits)
    assert "Laura Bianchi" in texts and "night shift" in texts
    assert len({h.chunk_id for h in hits}) == len(hits)  # no passage twice


def test_long_document_is_not_completed(super_admin):
    t = _tenant(super_admin, "Long")
    body = "".join(f"## Section {i}\n\n" + f"Paragraph {i} about topic {i}. " * 60 + "\n\n" for i in range(8))
    _upload(super_admin, t["id"], "long.md", ("# Manual\n\n" + body).encode())
    run_jobs(super_admin)
    hits = _ask([t["id"]], "topic 3")
    assert len(hits) <= 5  # the search limit: a long document is never sent whole
    assert retrieval.complete_short(_db(), []) == []


def _msg(role, content, status="ok"):
    return ChatMessage(id=uuid.uuid4(), chat_id=uuid.uuid4(), role=role, content=content, status=status)


def test_follow_up_search_reads_the_previous_answer():
    """"Which rule exposes it?" → "Who owns it?": the subject (172.16.30.5) is only in the answer."""
    history = [_msg("user", "Which firewall rule exposes it and on which port?"),
               _msg("assistant", "Rule **101** (`web-in`) allows traffic to 172.16.30.5 on port 443 [1].")]
    queries = _retrieval_query("Who owns it?", history)
    assert len(queries) == 3 and "172.16.30.5" in queries[2] and "[1]" not in queries[2] and "**" not in queries[2]
    assert _retrieval_query("Who owns it?", [*history[:1], _msg("assistant", "Not found.", "not_found")]) == \
        ["Who owns it?", "Which firewall rule exposes it and on which port?\nWho owns it?"]
    assert _retrieval_query("A long new question that has nothing to do with the previous one at all", history) == \
        ["A long new question that has nothing to do with the previous one at all"]


def test_inline_code_keeps_its_wildcards():
    """Level 2 read `url="*<dominio>*"` as `url="<dominio>"` and reported the command as changed."""
    q = 'Check with `index=proxy url="*<dominio>*" earliest=-7d` who clicked **now**.'
    assert units.plain(q) == 'Check with index=proxy url="*<dominio>*" earliest=-7d who clicked now.'
    assert units.plain("an *important* step") == "an important step"


def test_numbered_steps_go_on_after_a_code_block():
    """Steps 1, 1, 2, 1 in the chat: each code block between steps restarted the list."""
    blocks = fmt.blocks_of([
        {"type": "item", "numbered": True, "sentences": [{"text": "Search in Splunk.", "cite": [1]}]},
        {"type": "code", "code": "index=proxy", "cite": [1]},
        {"type": "item", "numbered": True, "sentences": [{"text": "Reset the password.", "cite": [1]}]},
        {"type": "item", "numbered": True, "sentences": [{"text": "Purge the message.", "cite": [1]}]},
        {"type": "paragraph", "sentences": [{"text": "Then close.", "cite": [1]}]},
        {"type": "item", "numbered": True, "sentences": [{"text": "New list.", "cite": [1]}]},
    ])
    md = fmt.render(blocks)
    assert "1. Search" in md and "2. Reset" in md and "3. Purge" in md and "1. New list" in md


def test_empty_code_fence_of_a_markdown_reply_is_dropped():
    reply = fmt.loose("| Rule | Action |\n|---|---|\n| 110 | deny |\n\n```json\n```")
    assert "```" not in reply.markdown and "| 110 | deny |" in reply.markdown


def test_absence_with_values_from_the_sources_is_not_uncited():
    """"Why the VPN uses port 443 is not documented" (a false premise): 443 is in the sources."""
    content = "The VPN uses port 10443 [1]. Why port 443 is used for the VPN is not documented."
    passages = {1: "vpn-in allow port 10443; web-in allow port 443 to 172.16.30.5"}
    issues = answer_check.level1(content, [{"n": 1, "tenant": "Customer #2"}], passages)
    assert issues == []
    # A value no source gives is still reported.
    issues = answer_check.level1(content.replace("port 443", "port 8443"), [{"n": 1, "tenant": "Customer #2"}], passages)
    assert issues


def test_history_note_is_internal():
    """A follow-up sent before level 2 finished: the model told the User "what I said before is not
    confirmed, do not use it" about an answer that was right."""
    for check in ({"level2": "pending", "issues": []}, {"issues": [{"level": [1], "kind": "value", "text": "x"}]}):
        assert "never mention it" in answer_check.history_note(check)


# --- Hybrid search: by meaning and by words (BM25) ------------------------------------------------

def test_bm25_words():
    from app.services import lexical
    assert lexical.words("Posso usare -PurgeType HardDelete su NTR-DC01 (10.20.1.10)?") == [
        "posso", "usare", "purgetype", "harddelete", "su", "ntr-dc01", "ntr", "dc01", "10.20.1.10", "10", "20", "1", "10"]
    q, d = lexical.query_vector("RDP regola 102"), lexical.document_vector("rdp-block regola 102 regola")
    assert set(q.indices) <= set(d.indices) and all(v == 1.0 for v in q.values)
    assert len(set(lexical.query_vector("1020").indices) & set(d.indices)) == 0  # whole words: 102 is not 1020


def test_words_reach_the_model(super_admin):
    """"Posso usare -PurgeType HardDelete?" was "not found": the runbook passage with the flag ranked
    below eight passages on phishing by meaning. By words (BM25) it comes first."""
    t = _tenant(super_admin, "Exact")
    for i in range(12):
        _upload(super_admin, t["id"], f"phishing_{i}.md",
                f"# Phishing {i}\n\nPhishing procedure {i}: report the phishing email, check the phishing "
                f"sender and the phishing links, purge the phishing message from mailboxes.\n".encode())
    _upload(super_admin, t["id"], "runbook.md",
            b"# Runbook\n\nNever use -PurgeType HardDelete without the approval of the SOC manager.\n")
    run_jobs(super_admin)
    tid = [uuid.UUID(t["id"])]
    hits = retrieval.search_tenants(_db(), tid, "Can I purge phishing with -PurgeType HardDelete?", limit=8)
    assert any("HardDelete" in p.text and p.keywords for p in hits)
    assert len({p.chunk_id for p in hits}) == len(hits)


def test_word_search_respects_tenants(super_admin):
    a, b = _tenant(super_admin, "TenantA"), _tenant(super_admin, "TenantB")
    _upload(super_admin, b["id"], "secret.md", b"# B\n\nHost NTR-ZZ99 belongs to tenant B only.\n")
    _upload(super_admin, a["id"], "a.md", b"# A\n\nNothing about hosts here.\n")
    run_jobs(super_admin)
    hits = retrieval.search_tenants(_db(), [uuid.UUID(a["id"])], "Who owns NTR-ZZ99?", limit=2)
    assert not any("NTR-ZZ99" in p.text for p in hits)


def test_reciprocal_rank_fusion():
    fused = retrieval.fuse([["a", "b", "c"], ["c", "d"]])
    assert max(fused, key=fused.get) == "c"  # high in both lists beats first in one
    assert set(fused) == {"a", "b", "c", "d"}


def test_collection_without_bm25_is_searched_by_meaning(super_admin):
    """A collection built before 0.7.8 has no BM25 vectors: it is searched by meaning, written to
    without them, and counted on the Embedding page until a Reindex."""
    from qdrant_client import models

    from app.services import lexical, vector_index
    tid = uuid.uuid4()
    name = vector_index.collection_name(tid)
    vector_index.client().create_collection(name, vectors_config=models.VectorParams(size=3, distance=models.Distance.COSINE))
    vector_index.upsert_chunks(tid, uuid.uuid4(), uuid.uuid4(), True, [(uuid.uuid4(), [1.0, 0, 0], lexical.document_vector("x y"))])
    assert vector_index.keyword_search(tid, lexical.query_vector("x"), 5) == []
    assert len(vector_index.search(tid, [1.0, 0, 0], 5)) == 1
    assert vector_index.stats()["without_keywords"] >= 1
    vector_index.delete_collection(name)


def test_unknown_text_blocks_are_kept():
    """A ransomware answer lost its first sentence ("it is a P1") and kept only its steps: the model
    had written it as a block type the format does not have."""
    blocks = fmt.blocks_of([
        {"type": "lead", "sentences": [{"text": "An active ransomware is a P1.", "cite": [1]}]},
        {"type": "h3", "text": "P1 handling", "cite": [1]},
        {"type": "list", "numbered": True, "items": [{"text": "Take it within 15 minutes.", "cite": [1]}, "Notify the customer."]},
        {"type": "divider"},
    ])
    md = fmt.render(blocks)
    assert md.startswith("An active ransomware is a P1 [1].")
    assert "### P1 handling" in md and "1. Take it within 15 minutes [1]." in md and "2. Notify the customer." in md


def test_follow_up_words_come_from_the_previous_answer(super_admin):
    """"Who owns it?" after an answer about 172.16.30.5: the subject is only in that answer."""
    t = _tenant(super_admin, "Chain")
    for i in range(12):
        _upload(super_admin, t["id"], f"backups_{i}.md", f"# Backups {i}\n\nTeam {i} runs the nightly backups of the storage.\n".encode())
    _upload(super_admin, t["id"], "assets.csv", b"host,ip,owner\nNTR-WEB01,172.16.30.5,Team Web\nNTR-FS01,10.20.2.40,Paolo Greco\n")
    run_jobs(super_admin)
    tid = [uuid.UUID(t["id"])]
    queries = ["Who owns it?", "Which rule exposes it?\nWho owns it?", "Rule 101 allows traffic to 172.16.30.5 on port 443\nWho owns it?"]
    hits = retrieval.search_tenants(_db(), tid, queries, limit=8)
    assert any("Team Web" in p.text for p in hits)


def test_uncited_heading_value_from_another_cited_passage():
    """"Contatto CISO per P1 nel weekend" over the contacts table [3]: P1 is in passage [1], cited in
    the same answer, not in the table. It was "Value not in the sources"."""
    blocks = fmt.blocks_of([
        {"type": "paragraph", "sentences": [{"text": "Nei weekend il Service Manager non è reperibile: per le P1 si chiama direttamente il CISO.", "cite": [1]}]},
        {"type": "heading", "text": "Contatto CISO per P1 nel weekend"},
        {"type": "table", "columns": ["Campo", "Valore"], "rows": [{"cells": ["Telefono", "+39 02 5550 1101"], "cite": [3]}]},
    ])
    passages = {1: "Nei weekend il Service Manager non è reperibile: per le P1 si chiama direttamente il CISO.",
                3: "| CISO | Laura Bianchi | +39 02 5550 1101 |"}
    cits = [{"n": 1, "tenant": "Customer #2"}, {"n": 3, "tenant": "Customer #2"}]
    assert answer_check.level1(fmt.render(blocks), cits, passages, units=units.from_blocks(blocks)) == []
    # A value no cited passage gives is still reported.
    blocks[1].sentences[0].text = "Contatto CISO per P3 nel weekend"
    assert answer_check.level1(fmt.render(blocks), cits, passages, units=units.from_blocks(blocks))


def test_documentation_statements_and_customer_names_in_prompts():
    """"La documentazione descrive l'escalation delle P1 in due documenti di Nordica Trasporti" was
    "Not supported": the judge took "Nordica Trasporti" (the customer's own name in its documents)
    as different from "Customer #2", and checked a document count as a procedure fact."""
    from app.services import prompts
    from app.services.answer_check import judge
    assert '"Customer #2"' in judge.SYSTEM and '"Nordica Trasporti"' in judge.SYSTEM
    assert "not a fact of the procedure" in judge.SYSTEM
    assert "Do not count the documents" in prompts.system_prompt(followups=True, title=False)


def test_every_passage_of_a_short_document_is_marked_whole(super_admin):
    """0.9.8: passages of a short document the search found by themselves are marked too, so the search
    planner keeps them with the one it takes (services/search_plan)."""
    t = _tenant(super_admin, "Nordica")
    _upload(super_admin, t["id"], "contacts.md", CONTACTS.encode())
    run_jobs(super_admin)
    hits = retrieval.search_tenants(_db(), [uuid.UUID(t["id"])], "CISO Service Manager weekend shift", limit=3)
    assert len(hits) > 1 and all(h.whole for h in hits)
    assert sum(1 for h in hits if h.completes is None) >= 1  # the found ones; the rest name what they complete
