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
