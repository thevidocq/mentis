"""Requests to a model with the reply streamed (server-sent events), shared by answers and tool steps.

Why: a reply that takes minutes (a local model on a small GPU, a long answer) keeps the connection silent until it
ends when it is not streamed, and the proxies on the way (nginx, Caddy, Cloudflare) close a silent connection: the
request ended in "504 Gateway time-out". Streamed, data flows while the model writes, and the read timeout counts from
the last data received, not from the request. A server that answers without streaming (a plain JSON reply) is read
as before.

The streamed events are joined into the shape of the provider's whole reply, so adapters.parse and the tool steps
read them unchanged. A server or proxy error (5xx) or a dropped connection is asked again once after a short wait.
"""

import json
import logging
import time

import httpx

from app.services.llm.adapters import CHAT_KINDS, chat_text
from app.services.llm.base import LLMError, status_error

_log = logging.getLogger("mentis.llm")

RETRY_STATUSES = {500, 502, 503, 504}
RETRY_AFTER_S = 3.0
# Settings a model may not accept, with the word its refusal names them by: left out, the request is sent again.
# Reasoning models accept only their default temperature; some models take no reasoning effort, or not every level.
OPTIONAL = (("temperature", "temperature"), ("reasoning_effort", "reasoning"))


def request(client_factory, kind: str, name: str, url: str, headers: dict, body: dict, api_key: str | None) -> dict:
    """POST `body` streamed; returns the whole reply as the provider's JSON. `client_factory()` gives an httpx.Client
    (its timeout is the longest wait for data). Raises LLMError as the callers did before."""
    body = {**body, "stream": True}
    if kind == "openai_chat":  # Mistral reports the usage without being asked
        body["stream_options"] = {"include_usage": True}
    for attempt in range(2):
        try:
            with client_factory() as client:
                status, data, text = _send(client, kind, url, headers, body)
                while status in (400, 422) and (refused := _refused(body, text)):
                    _log.info("%s: %s does not accept %s, asked again without it", name, body.get("model"), refused)
                    body.pop(refused)
                    status, data, text = _send(client, kind, url, headers, body)
        except httpx.TimeoutException:
            raise LLMError(f"{name} timed out") from None
        except httpx.HTTPError as e:
            if attempt == 0:
                time.sleep(RETRY_AFTER_S)
                continue
            raise LLMError(f"{name} not reachable: {e.__class__.__name__}") from None
        except (httpx.InvalidURL, ValueError):  # e.g. UnicodeError: a host name IDNA cannot encode ("api..x.com")
            raise LLMError(f"{name}: invalid address") from None
        if status in RETRY_STATUSES and attempt == 0:
            time.sleep(RETRY_AFTER_S)
            continue
        if status != 200:
            raise status_error(name, status, text, api_key)
        if data is None:
            raise LLMError(f"{name} returned non-JSON")
        return data
    raise LLMError(f"{name} not reachable")  # not reached: the second attempt returns or raises


def _refused(body: dict, text: str) -> str | None:
    """The optional setting of the request that the model's error is about, if any."""
    return next((key for key, word in OPTIONAL if key in body and word in text.lower()), None)


def _send(client: httpx.Client, kind: str, url: str, headers: dict, body: dict) -> tuple[int, dict | None, str]:
    """(status, the reply as JSON or None, the error text)."""
    with client.stream("POST", url, json=body, headers=headers) as r:
        if r.status_code != 200:
            r.read()
            return r.status_code, None, r.text
        if "text/event-stream" not in r.headers.get("content-type", ""):
            r.read()
            try:
                return 200, r.json(), ""
            except ValueError:
                return 200, None, r.text
        events = []
        for line in r.iter_lines():
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if not payload or payload == "[DONE]":
                continue
            try:
                event = json.loads(payload)
            except ValueError:
                continue
            if isinstance(event, dict):
                _raise_for_error(event)
                events.append(event)
    return 200, join(kind, events), ""


def _raise_for_error(event: dict) -> None:
    """An error sent inside the stream (Anthropic "error", OpenAI Responses "error" or "response.failed")."""
    kind = event.get("type")
    err = event.get("error")
    if kind == "response.failed":
        err = (event.get("response") or {}).get("error") or err
    if kind in ("error", "response.failed") or (err and "choices" not in event):
        message = err.get("message") if isinstance(err, dict) else str(err or "error")
        raise LLMError(f"Stream error: {str(message)[:200]}")


def join(kind: str, events: list[dict]) -> dict:
    """Streamed events joined into the provider's whole reply."""
    if kind == "anthropic":
        return _join_anthropic(events)
    if kind in CHAT_KINDS:
        return _join_chat(events)
    return _join_responses(events)


def _join_chat(events: list[dict]) -> dict:
    content: list[str] = []
    calls: dict[int, dict] = {}
    finish, usage = None, {}
    for e in events:
        if e.get("usage"):
            usage = e["usage"]
        for ch in e.get("choices") or []:
            delta = ch.get("delta") or {}
            content.append(chat_text(delta.get("content")))
            for c in delta.get("tool_calls") or []:
                call = calls.setdefault(c.get("index", len(calls)),
                                        {"id": None, "type": "function", "function": {"name": "", "arguments": ""}})
                if c.get("id"):
                    call["id"] = c["id"]
                fn = c.get("function") or {}
                call["function"]["name"] += fn.get("name") or ""
                call["function"]["arguments"] += fn.get("arguments") or ""
            if ch.get("finish_reason"):
                finish = ch["finish_reason"]
    message: dict = {"role": "assistant", "content": "".join(content)}
    if calls:
        message["tool_calls"] = [calls[i] for i in sorted(calls)]
    return {"choices": [{"message": message, "finish_reason": finish}], "usage": usage}


def _join_anthropic(events: list[dict]) -> dict:
    blocks: dict[int, dict] = {}
    partial: dict[int, list[str]] = {}
    usage: dict = {}
    stop = None
    for e in events:
        kind = e.get("type")
        if kind == "message_start":
            usage.update((e.get("message") or {}).get("usage") or {})
        elif kind == "content_block_start":
            block = dict(e.get("content_block") or {})
            if block.get("type") == "text":
                block["text"] = block.get("text") or ""
            blocks[e["index"]] = block
        elif kind == "content_block_delta":
            delta = e.get("delta") or {}
            if delta.get("type") == "text_delta":
                blocks.setdefault(e["index"], {"type": "text", "text": ""})["text"] += delta.get("text", "")
            elif delta.get("type") == "input_json_delta":
                partial.setdefault(e["index"], []).append(delta.get("partial_json", ""))
        elif kind == "message_delta":
            stop = (e.get("delta") or {}).get("stop_reason") or stop
            usage.update({k: v for k, v in (e.get("usage") or {}).items() if v is not None})
    for i, parts in partial.items():
        try:
            blocks[i]["input"] = json.loads("".join(parts) or "{}")
        except (ValueError, KeyError):
            blocks.setdefault(i, {})["input"] = {}
    return {"content": [blocks[i] for i in sorted(blocks)], "usage": usage, "stop_reason": stop}


def _join_responses(events: list[dict]) -> dict:
    """The Responses API ends its stream with the whole response ("response.completed" or "response.incomplete")."""
    for e in reversed(events):
        if e.get("type") in ("response.completed", "response.incomplete") and isinstance(e.get("response"), dict):
            return e["response"]
    text = "".join(e.get("delta", "") for e in events if e.get("type") == "response.output_text.delta")
    return {"output_text": text, "output": [], "status": "incomplete"}
