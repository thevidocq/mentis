"""Model replies are streamed, so no proxy closes a long silent request; the three API families' streams are joined
into their whole replies; a proxy's error page is reduced to its title; a server error is asked again once."""

import json

import httpx
import pytest

from app.services import llm
from app.services.llm import stream
from app.services.llm.tools import ToolConversation


def sse(events: list) -> httpx.Response:
    body = "".join(f"data: {e if isinstance(e, str) else json.dumps(e)}\n\n" for e in events)
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode())


def cfg(kind: str) -> dict:
    return {"id": "p", "name": "Ollama", "kind": kind, "base_url": "http://ollama:11434/v1", "model": "qwen3.5:9b",
            "api_key": None, "options": {}}


@pytest.fixture
def transport():
    def use(handler):
        llm.set_transport(httpx.MockTransport(handler))
    yield use
    llm.set_transport(None)


def test_a_chat_completions_stream_is_joined(transport):
    def server(request):
        body = json.loads(request.content)
        assert body["stream"] is True and body["stream_options"] == {"include_usage": True}
        return sse([{"choices": [{"index": 0, "delta": {"content": "The contact is "}}]},
                    {"choices": [{"index": 0, "delta": {"content": "the SOC lead."}, "finish_reason": "stop"}]},
                    {"choices": [], "usage": {"prompt_tokens": 900, "completion_tokens": 12}}, "[DONE]"])
    transport(server)
    reply = llm.call_provider(cfg("openai_chat"), "system", [llm.Turn("user", "Who?")])
    assert (reply.text, reply.input_tokens, reply.output_tokens, reply.stop) == ("The contact is the SOC lead.", 900, 12,
                                                                                  "stop")


def test_an_anthropic_stream_is_joined(transport):
    transport(lambda r: sse([
        {"type": "message_start", "message": {"usage": {"input_tokens": 40}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Call 1234."}},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 5}},
        {"type": "message_stop"}]))
    reply = llm.call_provider({**cfg("anthropic"), "base_url": "https://api.anthropic.com"}, "s", [llm.Turn("user", "q")])
    assert (reply.text, reply.input_tokens, reply.output_tokens, reply.stop) == ("Call 1234.", 40, 5, "end_turn")


def test_a_responses_stream_ends_with_the_whole_response(transport):
    whole = {"output_text": "Done.", "status": "completed", "usage": {"input_tokens": 3, "output_tokens": 1}}
    transport(lambda r: sse([{"type": "response.output_text.delta", "delta": "Done."},
                             {"type": "response.completed", "response": whole}]))
    assert llm.call_provider(cfg("openai_responses"), "s", [llm.Turn("user", "q")]).text == "Done."


def test_a_server_that_does_not_stream_is_read_as_before(transport):
    transport(lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "Plain."}, "finish_reason": "stop"}]}))
    assert llm.call_provider(cfg("openai_chat"), "s", [llm.Turn("user", "q")]).text == "Plain."


def test_tool_calls_are_joined_from_the_stream(transport):
    transport(lambda r: sse([
        {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "id": "c1", "function": {
            "name": "lookup", "arguments": "{\"host\": "}}]}}]},
        {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "function": {"arguments": "\"OSL-WS-0012\"}"}}]},
                      "finish_reason": "tool_calls"}]}]))
    conv = ToolConversation(cfg("openai_chat"), "s", "q", [{"name": "lookup", "description": "d", "parameters": {}}])
    turn = conv.step()
    assert [(c.id, c.name, c.arguments) for c in turn.calls] == [("c1", "lookup", {"host": "OSL-WS-0012"})]


def test_a_proxy_error_page_is_its_title_and_a_server_error_is_asked_again_once(transport, monkeypatch):
    monkeypatch.setattr(stream, "RETRY_AFTER_S", 0)
    page = ("<!DOCTYPE html>\n<!--[if lt IE 7]> <html class=\"no-js ie6 oldie\" lang=\"en-US\"> <![endif]-->\n"
            "<html><head><title>ollm.example.com | 504: Gateway time-out</title></head><body>…</body></html>")
    calls = []

    def server(request):
        calls.append(1)
        return httpx.Response(504, text=page, headers={"content-type": "text/html"})
    transport(server)
    with pytest.raises(llm.LLMError) as exc:
        llm.call_provider(cfg("openai_chat"), "s", [llm.Turn("user", "q")])
    assert len(calls) == 2
    assert str(exc.value) == "Ollama answered 504: HTML page: ollm.example.com | 504: Gateway time-out"

    calls.clear()

    def flaky(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(502, text="Bad gateway")
        return httpx.Response(200, json={"choices": [{"message": {"content": "Ok."}, "finish_reason": "stop"}]})
    transport(flaky)
    assert llm.call_provider(cfg("openai_chat"), "s", [llm.Turn("user", "q")]).text == "Ok." and len(calls) == 2
