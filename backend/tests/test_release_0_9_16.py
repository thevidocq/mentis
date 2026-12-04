"""0.9.16: two false alarms of the answer check (a phone followed by ". 25", a "not specified" value)
and the checker's reason kept whole."""

import json
import time

from app.services import llm
from app.services.answer_check import judge as judge_mod
from app.services.answer_check import values
from app.services.answer_check.units import Unit


def keys(text: str) -> list[tuple[str, str]]:
    return [(v.kind, v.key) for v in values.extract(text)]


def test_a_full_stop_and_a_space_end_a_phone_number():
    source = keys("La Luna, cellulare 6946992939. 25 euro per la doppia")
    answer = keys("cellulare 6946992939; 25 euro")
    assert ("phone", "6946992939") in source and ("phone", "6946992939") in answer
    assert ("number", "25") in source


def test_dotted_and_spaced_phones_still_read_whole():
    assert keys("tel. 02.5550.1188") == [("phone", "0255501188")]
    assert keys("tel. +39 02 5550 1188.") == [("phone", "390255501188")]
    assert keys("tel. 0030-22410 22469") == [("phone", "302241022469")]


def test_the_checker_knows_a_missing_value_is_not_an_error():
    assert "is not given" in judge_mod.SYSTEM and "do not give that value" in judge_mod.SYSTEM


def test_the_reason_is_kept_whole(monkeypatch):
    reason = "The passage [20] gives the price but not the phone; " * 8
    monkeypatch.setattr(llm, "call_provider", lambda *a, **k: llm.LLMReply(
        json.dumps({"unsupported": [{"s": 1, "reason": reason}]}), 10, 10, "end_turn"))
    unit = Unit(raw="Lydia Hotel, tel. non specificato", cites=[1], text="Lydia Hotel, tel. non specificato")
    out, _, _ = judge_mod._judge_group({"name": "x"}, [(0, unit)], [unit], {1: "Lydia Hotel € 40"}, 30, "g",
                                       time.monotonic() + 60)
    assert out[0]["reason"] == reason.strip() and len(out[0]["reason"]) > 200
