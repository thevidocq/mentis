"""0.9.10: every statement of an answer is checked, the groups at the same time."""

import threading
import time

import pytest

from app.services import llm
from app.services.answer_check import judge, units

P = {1: "Call Mario Rossi, +39 085 111 2233."}


def _answer(n: int) -> list:
    return units.split("\n".join(f"- Step {k}: call Mario Rossi [1]." for k in range(1, n + 1)))


def test_a_long_answer_is_checked_whole(monkeypatch):
    # 57 statements: 24 were checked before, the other 33 reported as "not checked".
    monkeypatch.setattr(llm, "call_provider", lambda *a, **k: llm.LLMReply(text='{"unsupported": []}'))
    v = judge.judge({"name": "C", "model": "m"}, _answer(57), P)
    assert v.checked == 57 and v.unchecked == 0


def test_the_groups_run_at_the_same_time_and_keep_their_order(monkeypatch):
    lock, now, peak = threading.Lock(), [0], [0]

    def call(cfg, system, turns, timeout=None):
        with lock:
            now[0] += 1
            peak[0] = max(peak[0], now[0])
        time.sleep(0.2)
        with lock:
            now[0] -= 1
        text = turns[0].content
        # flag S1 of the group whose first statement is step 21 (the third group)
        bad = '{"unsupported": [{"statement": 1, "reason": "x"}]}' if "S1: Step 21:" in text else '{"unsupported": []}'
        return llm.LLMReply(text=bad)

    monkeypatch.setattr(llm, "call_provider", call)
    us = _answer(40)
    t0 = time.monotonic()
    v = judge.judge({"name": "C", "model": "m"}, us, P)
    assert peak[0] > 1 and time.monotonic() - t0 < 0.6  # 4 groups in about one call's time
    assert [judge._statement(us[x["unit"]]) for x in v.unsupported] == [judge._statement(us[20])]


def test_a_failing_group_still_fails_the_check(monkeypatch):
    def call(cfg, system, turns, timeout=None):
        if "Step 15" in turns[0].content:
            raise llm.LLMError("down")
        return llm.LLMReply(text='{"unsupported": []}')

    monkeypatch.setattr(llm, "call_provider", call)
    with pytest.raises(llm.LLMError):
        judge.judge({"name": "C", "model": "m"}, _answer(30), P)


def test_the_provider_list_gives_the_model_limits(monkeypatch):
    from app.services.llm import registry

    assert registry._limits({"max_input_tokens": 1000000, "max_tokens": 128000}) == {"context_window": 1000000, "max_output": 128000}
    assert registry._limits({"max_model_len": 131072}) == {"context_window": 131072}
    assert registry._limits({"id": "x"}) == {}


def test_answer_tokens_fit_the_context_window():
    from app.services.llm.adapters import fit_max_tokens
    from app.services.llm.base import Turn

    prompt = [Turn("user", "x" * 300_000)]  # about 100,000 tokens
    assert fit_max_tokens(128000, 131072, "", prompt) == 131072 - 100000 - 512
    assert fit_max_tokens(16000, 1000000, "", prompt) == 16000
    assert fit_max_tokens(16000, None, "", prompt) == 16000


def test_provider_limits_are_checked():
    from app.services.llm_config import provider_problem

    ok = {"max_tokens": 128000, "context_window": 1000000}
    assert provider_problem("anthropic", "https://api.anthropic.com", ok) is None
    assert provider_problem("anthropic", "https://api.anthropic.com", {"max_tokens": 128001})
    assert provider_problem("anthropic", "https://api.anthropic.com", {"max_tokens": 20000, "context_window": 16000})
