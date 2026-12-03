"""Answers in blocks (0.7.0): every statement carries its own sources, so the check never guesses."""

import json
import uuid

from app.core import db as db_module
from app.models import ChatMessage
from app.services import answer_check
from app.services import answer_format as fmt
from app.services.answer_check import units as units_mod
from app.services.answer_check.judge import Verdict
from app.services.answer_check.replay import replay
from tests.test_answer_check import _ask
from tests.test_chat import _analyst, _provider, _setup
from tests.test_chat import fake_llm as _fake_llm

fake_llm = _fake_llm

# The production answer of 1 Dec (P1/P2 response times), as blocks.
MATRIX = {1: "P1: chiamata al reperibile primario con invio contestuale del ticket; se non risponde si chiama il sostituto.",
          2: "| P1 - Critica | Immediato; primo contatto entro 15 minuti dalla classificazione | Se non c'è risposta, riprovare "
             "sul contatto sostituto e scalare al livello successivo dopo 10 minuti, documentando ogni tentativo |\n"
             "| P2 - Alta | Entro 30 minuti dalla classificazione | Se non c'è risposta, secondo contatto dopo 15 minuti, "
             "con escalation al CISO/Service Manager secondo il rischio |"}
CITATIONS = [{"n": 1, "tenant": "Customer #2"}, {"n": 2, "tenant": "Customer #2"}]


def _matrix_reply(p2_time="entro 30 minuti dalla classificazione."):
    return {"blocks": [
        {"type": "paragraph", "sentences": [{"text": "Per il Customer #2, la matrice di escalation indica:", "cite": [2]}]},
        {"type": "item", "level": 1, "sentences": [
            {"text": "**P1 – Critica:** tempo obiettivo immediato; primo contatto entro 15 minuti dalla classificazione.", "cite": [2]},
            {"text": "Se non c'è risposta, riprovare sul contatto sostituto e scalare al livello successivo dopo 10 minuti.", "cite": [2]},
            {"text": "La chiamata va al reperibile primario con invio contestuale del ticket.", "cite": [1]}]},
        {"type": "item", "level": 1, "sentences": [
            {"text": f"**P2 – Alta:** {p2_time}", "cite": [2]},
            {"text": "Se non c'è risposta, secondo contatto dopo 15 minuti, con escalation al CISO/Service Manager secondo il rischio.",
             "cite": [2]}]}],
        "not_found": False, "followups": [], "title": None}


def _blocks(reply: dict):
    return fmt.parse(json.dumps(reply)).blocks


# --- Reading and writing the format ----------------------------------------------------------

def test_blocks_are_read_and_rendered_with_each_statement_cited():
    blocks = _blocks(_matrix_reply())
    md = fmt.render(blocks)
    assert md.splitlines()[0] == "Per il Customer #2, la matrice di escalation indica [2]:"
    assert "- **P1 – Critica:** tempo obiettivo immediato; primo contatto entro 15 minuti dalla classificazione [2]. Se non" in md
    assert md.count("[2]") == 5 and md.count("[1]") == 1


def test_weak_model_forms_are_tidied():
    blocks = fmt.blocks_of([
        {"type": "p", "sentences": ["Call Mario Rossi [1].", {"text": "Then Anna [2, 3].", "cite": "4"}]},
        {"type": "mystery", "text": "Kept as a paragraph [1]."},  # unknown type with text: kept (0.7.6)
        {"type": "divider"},                                    # no text: dropped
        {"type": "item", "level": 7, "numbered": True, "text": "Isolate the host", "cite": 2},
        {"type": "heading", "text": ""},
        {"type": "code", "code": "Get-Process\n```\nrm -rf /", "cites": [1]},
        {"type": "table", "columns": ["Role", "Name [1]"], "rows": [["Primary", "Mario | Rossi"], {"cells": ["Backup"], "cite": [2]}]},
    ])
    assert [b.type for b in blocks] == ["paragraph", "paragraph", "item", "code", "table"]
    assert [(s.text, s.cite) for s in blocks[0].sentences] == [("Call Mario Rossi.", [1]), ("Then Anna.", [4, 2, 3])]
    assert blocks[1].sentences[0].cite == [1]
    blocks = blocks[:1] + blocks[2:]
    assert blocks[1].level == fmt.MAX_LEVEL and blocks[1].sentences[0].cite == [2]
    assert "```" not in blocks[2].code  # a fence inside the code cannot close the chat's block
    assert blocks[3].columns == ["Role", "Name"] and blocks[3].rows[0].cells == ["Primary", "Mario / Rossi"]
    assert blocks[3].rows[1].cells == ["Backup", ""]


def test_render_lists_code_and_tables_as_the_chat_reads_them():
    blocks = fmt.blocks_of([
        {"type": "heading", "text": "Containment"},
        {"type": "item", "numbered": True, "sentences": [{"text": "Isolate the host.", "cite": [1]}]},
        {"type": "item", "level": 2, "sentences": [{"text": "With Defender.", "cite": [1]}]},
        {"type": "item", "numbered": True, "sentences": [{"text": "Reset the password.", "cite": [2]}]},
        {"type": "paragraph", "sentences": [{"text": "Run:", "cite": [1]}]},
        {"type": "code", "code": "Invoke-MdeIsolation -DeviceName WS-042", "cite": [1]},
        {"type": "table", "columns": ["Role", "Name"], "rows": [{"cells": ["Primary", "Mario Rossi"], "cite": [3]}]},
    ])
    assert fmt.render(blocks) == (
        "### Containment\n\n1. Isolate the host [1].\n    - With Defender [1].\n2. Reset the password [2].\n\n"
        "Run [1]:\n\n```\nInvoke-MdeIsolation -DeviceName WS-042\n```\n\n"
        "| Role | Name |\n|---|---|\n| Primary | Mario Rossi [3] |")


def test_a_reply_cut_at_the_token_limit_keeps_its_complete_blocks():
    text = json.dumps(_matrix_reply())
    cut = fmt.parse(text[: text.index("**P2")])
    assert cut.cut and [b.type for b in cut.blocks] == ["paragraph", "item"]
    assert not fmt.parse(text).cut


def test_the_older_markdown_shape_still_answers():
    reply = fmt.parse('{"answer": "Call Mario [1].", "not_found": false, "followups": ["x"], "title": "T"}')
    assert reply.blocks is None and reply.markdown == "Call Mario [1]." and reply.followups == ["x"]
    assert fmt.parse("plain text, no JSON") is None


# --- The statements the check reads ---------------------------------------------------------

def test_production_case_each_statement_has_its_own_source():
    blocks = _blocks(_matrix_reply())
    us = units_mod.from_blocks(blocks)
    assert all(u.cites for u in us)
    assert answer_check.level1(fmt.render(blocks), CITATIONS, MATRIX, names=["Customer #2"], units=us) == []
    # Every statement is found in the text the chat shows, so a flag lands on it.
    md = fmt.render(blocks)
    assert all(u.text in md for u in us)


def test_a_statement_without_source_takes_its_parent_never_a_neighbour():
    blocks = fmt.blocks_of([
        {"type": "paragraph", "sentences": [{"text": "Per P1:", "cite": [2]}]},
        {"type": "item", "sentences": [{"text": "primo contatto entro 15 minuti."}, {"text": "Poi il sostituto.", "cite": [1]}]},
        {"type": "item", "level": 2, "sentences": [{"text": "documentando ogni tentativo."}]},
        {"type": "paragraph", "sentences": [{"text": "Chiudere il ticket."}]},
    ])
    us = {u.plain: u for u in units_mod.from_blocks(blocks)}
    assert us["primo contatto entro 15 minuti"].cites == [2] and us["primo contatto entro 15 minuti"].inherited
    assert us["documentando ogni tentativo"].cites == [2, 1]
    assert us["Chiudere il ticket"].cites == []  # a paragraph of its own: uncited
    issues = answer_check.level1(fmt.render(blocks), CITATIONS, MATRIX, units=list(us.values()))
    assert [i["text"] for i in issues if i["kind"] == "uncited"] == ["Chiudere il ticket"]


def test_headings_code_and_tables_get_their_context():
    blocks = fmt.blocks_of([
        {"type": "heading", "text": "P3 – Media"},
        {"type": "item", "sentences": [{"text": "Canale: portale ITSM.", "cite": [2]}]},
        {"type": "paragraph", "sentences": [{"text": "Isolare con:", "cite": [1]}]},
        {"type": "code", "code": "Invoke-MdeIsolation"},
        {"type": "table", "columns": ["Ruolo", "Nome"], "rows": [{"cells": ["Primario", "Mario"]}, {"cells": ["Backup", "Anna"], "cite": [3]}]},
    ])
    us = units_mod.from_blocks(blocks)
    canale = next(u for u in us if u.plain.startswith("Canale"))
    assert canale.section == "P3 – Media"
    heading = us[0]
    assert heading.heading and heading.intro and heading.scope == [1, 2, 3]
    code = next(u for u in us if u.block == "code")
    assert code.cites == [1]
    rows = [u for u in us if u.block == "row" and not u.intro]
    assert [(r.raw, r.cites) for r in rows] == [("Ruolo: Primario | Nome: Mario", [3]), ("Ruolo: Backup | Nome: Anna", [3])]


# --- Soft issues: decided by level 2 -----------------------------------------------------------

def test_a_quantity_not_found_as_written_is_soft_and_level2_decides():
    blocks = _blocks(_matrix_reply(p2_time="entro 45 minuti dalla classificazione."))
    us = units_mod.from_blocks(blocks)
    l1 = answer_check.level1(fmt.render(blocks), CITATIONS, MATRIX, names=["Customer #2"], units=us)
    assert [(i["text"], i.get("soft")) for i in l1] == [("45 minuti", True)]
    statement = l1[0]["statement"]
    read = Verdict([], statements={u.text for u in us})
    # Level 2 read it and found it right: dropped. Rejected it: kept (found by both). Did not run: kept.
    assert answer_check.settle(l1, [], read) == []
    l2 = [{"level": [2], "kind": "statement", "text": statement, "statement": statement}]
    assert answer_check.merge(answer_check.settle(l1, l2, read), l2)[0]["level"] == [1, 2]
    assert answer_check.settle(l1, [], None) == l1
    # A contact is exact: never soft.
    hard = answer_check.level1("Chiamare il 333 1234567 [1].", CITATIONS, MATRIX)
    assert hard and not hard[0].get("soft")


def test_soft_issues_wait_for_level2_in_the_chat():
    check = {"level2": "pending", "issues": [{"level": [1], "kind": "value", "text": "45 minuti", "soft": True},
                                             {"level": [1], "kind": "value", "text": "333 1234567"}]}
    assert [i["text"] for i in answer_check.public(check)["issues"]] == ["333 1234567"]
    assert len(answer_check.public({**check, "level2": "unavailable"})["issues"]) == 2


def test_the_chat_answers_in_blocks_end_to_end(super_admin, fake_llm):
    _provider(super_admin)
    alfa, _ = _setup(super_admin)
    an = _analyst(super_admin)
    fake_llm.reply_override = json.dumps({"blocks": [
        {"type": "paragraph", "sentences": [{"text": "Escalate brute force attacks to **Mario Rossi**.", "cite": [1]}]},
        {"type": "item", "sentences": [{"text": "Phone 111.", "cite": [1]}]}], "not_found": False, "followups": [], "title": "T"})
    ex, msg = _ask(an, alfa["id"])
    assert ex["answer"]["content"] == "Escalate brute force attacks to **Mario Rossi** [1].\n\n- Phone 111 [1]."
    assert [c["n"] for c in ex["answer"]["citations"]] == [1]
    assert msg["check"]["issues"] == [] and msg["check"]["level2"] == "ok"
    # The checker read one statement per sentence, each with its own source.
    assert "S2: Phone 111 (cites [1])" in fake_llm.check_requests[-1]["body"]["messages"][0]["content"]
    # The blocks stay with the check, for a replay; the browser never gets them.
    assert "blocks" not in msg["check"]
    db = next(db_module.get_db())
    stored = db.get(ChatMessage, uuid.UUID(msg["id"])).check
    assert stored["blocks"][1]["sentences"][0]["text"] == "Phone 111."
    report = replay(db, days=1)
    assert report.answers >= 1 and report.changes == []
    db.close()


# --- Production 1 Dec, on 0.7.0 -----------------------------------------------------------------

def test_the_section_heading_is_part_of_the_passage_the_check_reads():
    from app.services.answer import checked_text
    passage = checked_text("Collect source IP, destination IP and port from SecurityEvent.", "uc_rdp.json",
                           "Remote Desktop Network Brute force (ASIM Network Session schema)")
    content = "Per un attacco di brute force su Remote Desktop, raccogliere IP sorgente e destinazione [1]."
    assert answer_check.level1(content, [{"n": 1}], {1: passage}) == []


def test_saying_what_the_documentation_lacks_is_not_a_claim():
    blocks = fmt.blocks_of([
        {"type": "heading", "text": "Customer #1"},
        {"type": "paragraph", "sentences": [{"text": "La documentazione non indica chi contattare per un P1."},
                                            {"text": "Numeri di telefono e reperibilità per Customer #1 non sono presenti nella documentazione."}]},
        {"type": "paragraph", "sentences": [{"text": "Per un P1 telefonare al reperibile primario.", "cite": [1]}]},
    ])
    us = units_mod.from_blocks(blocks)
    issues = answer_check.level1(fmt.render(blocks), CITATIONS, MATRIX, names=["Customer #1", "Customer #2"], units=us)
    assert not [i for i in issues if i["kind"] == "uncited"], issues
    blank = answer_check.names_blank([], ["Customer #1"])
    assert all(units_mod.not_a_claim(u, blank) for u in us if not u.cites)
    # A phone number in such a sentence is still a value to check.
    assert not units_mod.not_a_claim(units_mod.Unit(raw="La documentazione non riporta il 333 1234567"), blank)


def test_a_table_cites_before_the_closing_stop():
    assert fmt.row_md(fmt.Row(["P1", "documentare ogni tentativo."], [2])) == "| P1 | documentare ogni tentativo [2]. |"


def test_a_priority_in_a_cited_sentence_about_what_is_missing_names_the_topic():
    content = ("La documentazione del Customer #2 non copre la chiusura di un incidente P1 senza approvazione del cliente; "
               "di seguito la procedura generale [1].")
    citations = [{"n": 1, "tenant": "General Knowledge Base"}]
    assert answer_check.level1(content, citations, {1: "Chiusura: verificare attività correlate."}, names=["Customer #2"]) == []
    # A priority stated as a fact is still checked.
    assert answer_check.level1("Il ransomware è un P1 [1].", citations, {1: "Ransomware: priorità P2."})


def test_a_command_wrapped_over_two_pdf_lines_is_the_same_command():
    passage = ("Comando di isolamento: Invoke-MdeIsolation -DeviceName AUD-WS-017 -IsolationType\nFull\n"
               "2. Comunicazione")
    content = "Isolare l'host [1]:\n\n```\nInvoke-MdeIsolation -DeviceName AUD-WS-017 -IsolationType Full\n```"
    assert answer_check.level1(content, [{"n": 1}], {1: passage}) == []
    # A flag the passage does not have is still caught.
    bad = content.replace("Full", "Full -Force")
    assert [i["text"] for i in answer_check.level1(bad, [{"n": 1}], {1: passage})] == ["-Force"]


def test_document_names_are_labels_and_the_checker_sees_the_version():
    """Production, 1 Dec: "ScalpGuard Rapporto.docx, versione 1" was "not supported": the checker did
    not see the version the model read in the source."""
    from app.services.answer import checked_text
    from app.services.answer_check.runner import _with_documents

    assert checked_text("Testo.", "ScalpGuard Rapporto.docx", None, 1).startswith("Document: ScalpGuard Rapporto.docx (version 1)")
    result = type("R", (), {"citations": [{"n": 1, "document": "Procedura #7 escalation.docx"}]})()
    names = _with_documents(["Customer #1"], result)
    blank = answer_check.names_blank([], names)
    assert blank("Secondo Procedura #7 escalation il contatto è Mario") == "Secondo il contatto è Mario"
    # A digit in a cited document's name is not a value to check.
    assert answer_check.level1("La Procedura #7 escalation.docx indica di chiamare Mario [1].", [{"n": 1}],
                               {1: "Chiamare Mario."}, names=names) == []


def test_a_markdown_reply_with_field_lines_and_items_cited_once():
    """Production, 1 Dec (All customers, Haiku): a Markdown reply ending with "_followups: []" showed
    that line as text, flagged; items cited once at their end had their first sentence "uncited"."""
    reply = fmt.loose("## Alberghi\n\n- **Pink Elephant**: Erodotou 42. Nel 2004 a 50 euro [1].\n\n_followups: [\"Prezzi?\"]\nnot_found: false\n")
    assert reply.markdown.endswith("50 euro [1].") and reply.followups == ["Prezzi?"] and not reply.not_found
    passages = {1: "Pink Elephant Pension, Erodotou 42. Nel 2004 la doppia a 50 euro."}
    assert answer_check.level1(reply.markdown, [{"n": 1}], passages) == []
    # In blocks too: the next cited sentence of the same item.
    blocks = fmt.blocks_of([{"type": "item", "sentences": [{"text": "Pink Elephant: Erodotou 42."},
                                                           {"text": "Nel 2004 a 50 euro.", "cite": [1]}]}])
    us = units_mod.from_blocks(blocks)
    assert us[0].cites == [1] and us[0].inherited
    assert answer_check.level1(fmt.render(blocks), [{"n": 1}], passages, units=us) == []
    # A wrong value in the uncited sentence is still caught against that passage.
    bad = reply.markdown.replace("Erodotou 42", "Erodotou 44")
    assert answer_check.level1(bad, [{"n": 1}], passages)


# --- 0.8.7: the answer as prose and then as JSON (production, 3 Dec, Claude Haiku) ------------

# The model wrote the answer as Markdown and then the same answer as a bare list of blocks, without
# the {"blocks": ...} wrapper: the chat showed the JSON under the answer.
PROSE_THEN_JSON = (
    "Il jump host è **NTR-JMP01**, con IP 10.20.0.5. L'RDP diretto ai server è vietato e va usato questo host [1].\n\n"
    "La documentazione non descrive la procedura di accesso a NTR-JMP01.\n\n"
    '[{"type":"paragraph","sentences":[{"text":"Il jump host è **NTR-JMP01**, con IP 10.20.0.5, e l\'RDP diretto ai server '
    'è vietato: va usato questo host.","cite":[1]}]},'
    '{"type":"paragraph","sentences":[{"text":"Il gateway VPN è vpn.nordica-trasporti.example, porta 10443.","cite":[4]}]},'
    '{"type":"paragraph","sentences":[{"text":"La documentazione non descrive la procedura di accesso a NTR-JMP01.","missing":true}]}]'
)


def test_prose_followed_by_bare_blocks_shows_the_blocks_only():
    reply = fmt.parse(PROSE_THEN_JSON)
    assert reply is not None and reply.blocks is not None
    md = fmt.render(reply.blocks)
    assert '"type"' not in md and "sentences" not in md
    assert md.startswith("Il jump host è **NTR-JMP01**")
    assert "[4]" in md
    assert reply.blocks[-1].sentences[0].missing is True


def test_bare_list_of_blocks_is_a_reply():
    reply = fmt.parse('[{"type":"paragraph","sentences":[{"text":"Chiamare Mario Rossi.","cite":[2]}]}]')
    assert reply is not None and fmt.render(reply.blocks) == "Chiamare Mario Rossi [2]."


def test_reply_object_after_prose_is_read():
    text = 'Ecco la risposta:\n{"blocks":[{"type":"paragraph","sentences":[{"text":"P1 entro 15 minuti.","cite":[2]}]}],"not_found":false,"followups":["E per P2?"]}'
    reply = fmt.parse(text)
    assert reply is not None and reply.followups == ["E per P2?"]
    assert fmt.render(reply.blocks) == "P1 entro 15 minuti [2]."


def test_plain_markdown_with_brackets_stays_markdown():
    # Citations and a JSON example that is not a reply do not turn Markdown into blocks.
    text = 'Usare il filtro [1]: `{"severity": "high"}` e la lista [2].'
    assert fmt.parse(text) is None
