"""Mistral as an AI provider: the Chat Completions format with its differences."""

import json

import httpx
import pytest

from app.services import llm
from app.services.llm import registry
from app.services.llm.tools import ToolConversation

CFG = {"id": "x", "name": "Mistral", "kind": "mistral", "base_url": "https://api.mistral.ai/v1", "model": "mistral-5-flash",
       "api_key": "secret-key", "options": {}}


@pytest.fixture
def mistral():
    """Answers in turn with the given responses; keeps the requests."""
    sent: list[httpx.Request] = []
    replies: list[httpx.Response] = []

    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return replies.pop(0)

    registry.set_transport(httpx.MockTransport(handle))
    yield sent, replies
    registry.set_transport(None)


def _events(*events: dict) -> httpx.Response:
    text = "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"
    return httpx.Response(200, text=text, headers={"content-type": "text/event-stream"})


def _delta(delta: dict, finish: str | None = None, **more) -> dict:
    return {"choices": [{"index": 0, "delta": delta, "finish_reason": finish}], **more}


def test_an_answer_keeps_the_text_and_not_the_reasoning(mistral):
    sent, replies = mistral
    replies.append(_events(
        _delta({"role": "assistant", "content": [{"type": "thinking", "thinking": [{"type": "text", "text": "Let me see."}]}]}),
        _delta({"content": [{"type": "text", "text": "Call the "}]}), _delta({"content": "on-call."}),
        _delta({"content": ""}, "stop", usage={"prompt_tokens": 120, "completion_tokens": 9})))
    reply = llm.call_provider(CFG, "Rules", [llm.Turn("user", "Who do I call?")])
    assert (reply.text, reply.input_tokens, reply.output_tokens, reply.stop) == ("Call the on-call.", 120, 9, "stop")
    body = json.loads(sent[0].content)
    assert str(sent[0].url) == "https://api.mistral.ai/v1/chat/completions"
    assert sent[0].headers["authorization"] == "Bearer secret-key"
    assert body["stream"] is True and "stream_options" not in body
    assert body["max_tokens"] == 16000 and body["messages"][0] == {"role": "system", "content": "Rules"}


@pytest.mark.parametrize("status", [400, 422])
def test_settings_the_model_refuses_are_left_out(mistral, status):
    sent, replies = mistral
    replies += [httpx.Response(status, json={"detail": [{"loc": ["body", "reasoning_effort"], "msg": "Input should be 'none' or 'high'"}]}),
                httpx.Response(status, json={"message": "temperature is not supported"}), _events(_delta({"content": "ready"}, "stop"))]
    reply = llm.call_provider({**CFG, "options": {"reasoning_effort": "low"}}, "s", [llm.Turn("user", "q")])
    assert reply.text == "ready"
    bodies = [json.loads(r.content) for r in sent]
    assert [("reasoning_effort" in b, "temperature" in b) for b in bodies] == [(True, True), (False, True), (False, False)]


def test_another_refusal_is_said_once_with_its_reason(mistral):
    sent, replies = mistral
    replies.append(httpx.Response(402, json={"detail": "You need a subscription to access this API"}))
    with pytest.raises(llm.LLMError, match=r"402 \(no credit or subscription for the API\)"):
        llm.call_provider(CFG, "s", [llm.Turn("user", "q")])
    assert len(sent) == 1


def test_the_list_has_the_models_that_chat_with_their_window(mistral):
    sent, replies = mistral
    replies.append(httpx.Response(200, json={"data": [
        {"id": "mistral-5-flash", "max_context_length": 1048576, "capabilities": {"completion_chat": True, "function_calling": True}},
        {"id": "mistral-embed", "max_context_length": 8192, "capabilities": {"completion_chat": False}},
        {"id": "a-new-one"}]}))
    assert llm.list_models(CFG) == [{"id": "a-new-one", "label": "a-new-one"},
                                    {"id": "mistral-5-flash", "label": "mistral-5-flash", "context_window": 1048576}]
    assert str(sent[0].url) == "https://api.mistral.ai/v1/models"


def test_a_lookup_goes_back_with_the_call_it_answers(mistral):
    sent, replies = mistral
    call = {"id": "D681PevKs", "function": {"name": "host_alerts", "arguments": "{\"host\": \"NTR-DC01\"}"}, "index": 0}
    replies += [_events(_delta({"content": "", "tool_calls": [call]}, "tool_calls", usage={"prompt_tokens": 50, "completion_tokens": 5})),
                _events(_delta({"content": "Two alerts."}, "stop"))]
    talk = ToolConversation(CFG, "Rules", "Alerts of NTR-DC01?", [{"name": "host_alerts", "description": "d", "parameters": {"type": "object"}}])
    turn = talk.step()
    assert [(c.id, c.name, c.arguments) for c in turn.calls] == [("D681PevKs", "host_alerts", {"host": "NTR-DC01"})]
    talk.add_results([("D681PevKs", "2 alerts")])
    assert talk.step().text == "Two alerts."
    messages = json.loads(sent[1].content)["messages"]
    assert [m["role"] for m in messages] == ["system", "user", "assistant", "tool"]
    assert messages[2]["tool_calls"][0]["id"] == messages[3]["tool_call_id"] == "D681PevKs"
