"""0.10.1: a statement its cited passage does not support, but another passage of the answer does,
is a wrong citation, not "not supported by the sources" (VLX-FS02 cited from the data-breach policy
while the asset inventory states it)."""

import json

from app.services import answer_check, llm
from app.services.answer_check import judge as judge_mod
from app.services.answer_check import runner
from app.services.answer_check.units import Unit

POLICY = "Un data breach è ogni violazione di sicurezza che comporta la perdita di dati personali."
INVENTORY = "VLX-FS02 | File server Piacenza | Tier 2 | backup giornaliero"
TEXT = "VLX-FS02 è un file server Tier 2 a Piacenza con backup giornaliero."


def units():
    return [Unit(raw=TEXT, text=TEXT, cites=[1], at="b0s0")]


def fake(found):
    """The first call rejects the statement; the second (relocation) answers `found`."""
    calls = []

    def call(cfg, system, turns, **k):
        calls.append((system, turns[0].content))
        if system == judge_mod.RELOCATE:
            return llm.LLMReply(json.dumps({"found": found}), 50, 5, "end_turn")
        return llm.LLMReply(json.dumps({"unsupported": [{"s": 1, "reason": "passage [1] says nothing about VLX-FS02"}]}), 50, 5, "end_turn")
    return call, calls


def test_a_statement_in_another_passage_is_a_wrong_citation(monkeypatch):
    call, calls = fake([{"s": 1, "passages": [2]}])
    monkeypatch.setattr(llm, "call_provider", call)
    issues, verdict = answer_check.level2({"name": "x", "model": "m"}, TEXT, {1: POLICY, 2: INVENTORY}, units=units())
    assert len(calls) == 2
    # The relocation reads only the passages the statement did not cite.
    assert INVENTORY in calls[1][1] and POLICY not in calls[1][1]
    (i,) = issues
    assert i["wrong_source"] and i["cites"] == [2] and i["at"] == "b0s0"
    assert "passage 2" in i["reason"] and verdict.input_tokens == 100


def test_a_statement_no_passage_states_stays_not_supported(monkeypatch):
    call, _ = fake([])
    monkeypatch.setattr(llm, "call_provider", call)
    (i,), _ = answer_check.level2({"name": "x", "model": "m"}, TEXT, {1: POLICY, 2: INVENTORY}, units=units())
    assert not i.get("wrong_source") and "VLX-FS02" in i["reason"]


def test_a_passage_it_already_cited_or_unknown_is_never_taken(monkeypatch):
    call, _ = fake([{"s": 1, "passages": [1]}, {"s": 1, "passages": [9]}])
    monkeypatch.setattr(llm, "call_provider", call)
    (i,), _ = answer_check.level2({"name": "x", "model": "m"}, TEXT, {1: POLICY, 2: INVENTORY}, units=units())
    assert not i.get("wrong_source")


def test_a_failing_relocation_keeps_the_first_verdict(monkeypatch):
    def call(cfg, system, turns, **k):
        if system == judge_mod.RELOCATE:
            raise llm.LLMError("down")
        return llm.LLMReply(json.dumps({"unsupported": [{"s": 1, "reason": "no"}]}), 1, 1, "end_turn")
    monkeypatch.setattr(llm, "call_provider", call)
    (i,), _ = answer_check.level2({"name": "x", "model": "m"}, TEXT, {1: POLICY, 2: INVENTORY}, units=units())
    assert not i.get("wrong_source") and i["reason"] == "no"


def test_nothing_to_relocate_against_costs_no_call(monkeypatch):
    call, calls = fake([])
    monkeypatch.setattr(llm, "call_provider", call)
    answer_check.level2({"name": "x", "model": "m"}, TEXT, {1: POLICY}, units=units())
    assert len(calls) == 1


def test_the_right_passage_is_added_to_the_sources():
    every = {1: {"n": 1, "document": "policy"}, 2: {"n": 2, "document": "inventory"}}
    issues = [{"kind": "statement", "wrong_source": True, "cites": [2]}, {"kind": "statement", "cites": [1]}]
    assert runner.add_sources([every[1]], issues, every) == [every[2]]
    assert runner.add_sources([every[1], every[2]], issues, every) == []


def test_the_relocation_prompt_keeps_the_rules():
    assert "is not given" in judge_mod.RELOCATE and '"found"' in judge_mod.RELOCATE
    assert '"unsupported"' not in judge_mod.RELOCATE


# --- The source corrected in the answer (0.10.1) -------------------------------------------------

from types import SimpleNamespace  # noqa: E402

from app.services import answer_format  # noqa: E402

BLOCKS = [
    {"type": "paragraph", "sentences": [
        {"text": "VLX-FS02 è un file server Tier 2 a Piacenza, ma la documentazione non specifica i dati personali.", "missing": True},
        {"text": "Un data breach è ogni violazione di dati personali.", "cite": [1]}]},
    {"type": "table", "columns": ["Host", "Tier"], "rows": [{"cells": ["VLX-FS02", "Tier 2"], "cite": [1]}]},
    {"type": "code", "code": "Get-Process", "cite": [1]},
]


def test_recite_sets_the_sources_of_a_sentence_a_row_and_code():
    b = answer_format.blocks_of(BLOCKS)
    assert answer_format.recite(b, "b0s0", [3]) == [] and b[0].sentences[0].cite == [3] and not b[0].sentences[0].missing
    assert answer_format.recite(b, "b1r0", [3]) == [1] and b[1].rows[0].cite == [3]
    assert answer_format.recite(b, "b2", [3]) == [1] and b[2].cite == [3]
    assert answer_format.recite(b, "b1h", [3]) is None and answer_format.recite(b, "b9s0", [3]) is None
    assert answer_format.recite(b, "b0s0", []) is None
    assert answer_format.cited_order("a [3]. b [1] c [3] [42](https://x)") == [3, 1]


def test_the_runner_rebuilds_the_answer_with_the_right_source(monkeypatch):
    monkeypatch.setattr(runner, "documented_names", lambda db, chat, result, issues: issues)
    monkeypatch.setattr(runner, "question_values", lambda result, issues: issues)
    blocks = answer_format.blocks_of(BLOCKS[:1])
    text = answer_format.render(blocks)
    every = {1: {"n": 1, "document": "policy"}, 3: {"n": 3, "document": "inventory"}}
    result = SimpleNamespace(blocks=blocks, content=text, citations=[every[1]], all_citations=every,
                             passage_texts={1: POLICY, 3: INVENTORY}, general_passages=set(), source_names=[],
                             language=None, cut=False, units=answer_check.units.from_blocks(blocks), question=None)
    moved = {"level": [2], "kind": "statement", "text": "x", "statement": "VLX-FS02 è un file server", "at": "b0s0",
             "wrong_source": True, "moved": True, "cites": [3], "was": []}
    other = {"level": [2], "kind": "statement", "text": "y", "at": "b0s1"}
    l1, l2, recited = runner.recite(None, None, result, [], [moved, other])
    assert l2 == [other]
    assert recited == [{"at": "b0s0", "text": "VLX-FS02 è un file server", "was": [], "now": [3]}]
    assert "Piacenza, ma la documentazione non specifica i dati personali [3]." in result.content
    assert [c["n"] for c in result.citations] == [3, 1]
    assert not any(i["kind"] == "uncited" for i in l1)


def test_nothing_to_correct_leaves_the_answer_as_it_is(monkeypatch):
    blocks = answer_format.blocks_of(BLOCKS[:1])
    result = SimpleNamespace(blocks=blocks, content="same", citations=[])
    issue = {"level": [2], "kind": "statement", "text": "y", "at": "b0s1"}
    assert runner.recite(None, None, result, ["l1"], [issue]) == (["l1"], [issue], [])
    md = SimpleNamespace(blocks=None, content="same", citations=[])
    moved = {**issue, "moved": True, "cites": [3]}
    assert runner.recite(None, None, md, [], [moved]) == ([], [moved], [])  # no blocks: shown as a wrong source
    assert md.content == "same"


def test_the_writer_keeps_facts_out_of_the_missing_sentence():
    from app.services import prompts

    assert "never in the \"missing\" sentence" in prompts.system_prompt(False, False, live=False)
