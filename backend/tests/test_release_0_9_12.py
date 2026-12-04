"""0.9.12: Ollama's context window from /api/show; a request that does not fit says so."""

import json

import httpx

from app.services import llm
from app.services.llm.base import status_error

CFG = {"kind": "openai_chat", "base_url": "http://ollama:11434/v1", "api_key": None}


def _ollama(show: dict | None, status: int = 200):
    seen = []

    def handler(req: httpx.Request):
        seen.append((str(req.url), json.loads(req.content or b"{}")))
        return httpx.Response(status, json=show or {})

    llm.set_transport(httpx.MockTransport(handler))
    return seen


def test_a_context_set_on_the_ollama_model_wins():
    seen = _ollama({"parameters": "stop <|end|>\nnum_ctx 32768", "model_info": {"llama.context_length": 131072}})
    try:
        assert llm.model_limits(CFG, "llama3.1:8b") == {"context_window": 32768, "source": "ollama"}
        assert seen[0] == ("http://ollama:11434/api/show", {"model": "llama3.1:8b"})
    finally:
        llm.set_transport(None)


def test_else_the_model_maximum_to_check():
    _ollama({"model_info": {"gptoss.context_length": 131072}})
    try:
        assert llm.model_limits(CFG, "gpt-oss:120b") == {"context_window": 131072, "source": "ollama_max"}
    finally:
        llm.set_transport(None)


def test_a_provider_that_does_not_say():
    _ollama(None, status=404)  # not Ollama: no /api/show
    try:
        assert llm.model_limits(CFG, "gpt-x") == {}
    finally:
        llm.set_transport(None)


def test_the_limits_route(super_admin):
    _ollama({"model_info": {"qwen2.context_length": 32768}})
    try:
        r = super_admin.post("/api/llm/model-limits", json={**CFG, "base_url": "http://ollama:11434/v1", "model": "qwen2.5"})
        assert r.status_code == 200 and r.json()["context_window"] == 32768
        r = super_admin.post("/api/llm/model-limits", json={"kind": "anthropic", "base_url": "https://api.anthropic.com", "model": "c"})
        assert r.json() == {}
    finally:
        llm.set_transport(None)


def test_a_request_too_long_for_the_window_says_what_to_check():
    for body in ('{"error":{"code":"context_length_exceeded","message":"This model\'s maximum context length is 131072 tokens"}}',
                 '{"type":"error","error":{"type":"invalid_request_error","message":"prompt is too long: 210000 tokens > 200000 maximum"}}'):
        assert "Context window in AI providers" in str(status_error("GPT-OSS", 400, body))
    assert "Context window" not in str(status_error("GPT-OSS", 400, '{"error":"bad temperature"}'))
