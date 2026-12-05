"""Calling a configured provider, with failover to the tenant's fallback."""

import logging
import re
import time

import httpx

from app.core import crypto
from app.models import LlmProvider
from app.services.llm import adapters
from app.services.llm.base import LLMError, LLMRefusal, LLMReply, Turn, status_error

_log = logging.getLogger("mentis.llm")

KINDS = {
    "anthropic": "Anthropic Messages API",
    "openai_chat": "OpenAI Chat Completions (OpenAI, Ollama, vLLM)",
    "openai_responses": "OpenAI Responses API (OpenAI, vLLM)",
}

# Starting points for the "Add provider" form: API type and address only. The model is chosen
# from the list the provider returns (GET /models), so no model name is hard-coded here.
PRESETS = [
    {"label": "Anthropic", "kind": "anthropic", "base_url": "https://api.anthropic.com", "model": "", "options": {}},
    {"label": "OpenAI", "kind": "openai_chat", "base_url": "https://api.openai.com/v1", "model": "", "options": {}},
    {"label": "OpenAI (Responses API)", "kind": "openai_responses", "base_url": "https://api.openai.com/v1", "model": "", "options": {}},
    {"label": "vLLM (internal)", "kind": "openai_responses", "base_url": "http://vllm:8000/v1", "model": "", "options": {}},
    {"label": "Ollama (local)", "kind": "openai_chat", "base_url": "http://ollama:11434/v1", "model": "", "options": {}},
]

_transport: httpx.BaseTransport | None = None


def set_transport(transport: httpx.BaseTransport | None) -> None:
    """Tests route every provider call through a mock transport."""
    global _transport
    _transport = transport


def provider_config(p: LlmProvider) -> dict:
    return {
        "id": str(p.id), "name": p.name, "kind": p.kind, "base_url": p.base_url, "model": p.model,
        "api_key": crypto.decrypt(p.api_key_enc) if p.api_key_enc else None, "options": p.options or {},
    }


def call_provider(cfg: dict, system: str, turns: list[Turn], timeout: float = 120) -> LLMReply:
    url, headers, body = adapters.build(cfg["kind"], cfg["base_url"], cfg["model"], cfg["api_key"], cfg["options"], system, turns)
    try:
        with httpx.Client(timeout=timeout, transport=_transport) as client:
            r = client.post(url, json=body, headers=headers)
            if r.status_code == 400 and "temperature" in body and "temperature" in r.text.lower():
                # Some models (reasoning models) accept only their default temperature: ask again without it.
                body.pop("temperature")
                r = client.post(url, json=body, headers=headers)
    except httpx.TimeoutException:
        raise LLMError(f"{cfg['name']} timed out") from None
    except httpx.HTTPError as e:
        raise LLMError(f"{cfg['name']} not reachable: {e.__class__.__name__}") from None
    except (httpx.InvalidURL, ValueError):  # e.g. UnicodeError: a host name IDNA cannot encode ("api..x.com")
        raise LLMError(f"{cfg['name']}: invalid address") from None
    if r.status_code != 200:
        raise status_error(cfg["name"], r.status_code, r.text, cfg["api_key"])
    try:
        data = r.json()
    except ValueError:
        raise LLMError(f"{cfg['name']} returned non-JSON") from None
    reply = adapters.parse(cfg["kind"], data)
    if reply.stop in adapters.REFUSED:
        # Declined, with or without a start of text: the model's choice, not a failure (0.10.5).
        _log.warning("%s (%s) declined to answer (stop: %s)", cfg["name"], cfg["model"], reply.stop)
        raise LLMRefusal(f"{cfg['name']} declined to answer (stop: {reply.stop})")
    if not reply.text.strip():
        # Say why: a token limit used up before any text (reasoning models), a refusal, or nothing.
        why = f"stop: {reply.stop}" if reply.stop else "no stop reason"
        out = f", {reply.output_tokens} output tokens of {body_limit(body)}" if reply.output_tokens is not None else ""
        _log.warning("%s (%s) returned an empty answer (%s%s)", cfg["name"], cfg["model"], why, out)
        raise LLMError(f"{cfg['name']} returned an empty answer ({why}{out})")
    return reply


def body_limit(body: dict):
    """The token limit sent in a request body, whatever the API family calls it."""
    return next((body[k] for k in ("max_tokens", "max_completion_tokens", "max_output_tokens") if k in body), "?")


def _models_request(cfg: dict) -> tuple[str, dict]:
    base = cfg["base_url"].rstrip("/")
    if cfg["kind"] == "anthropic":
        headers = {"anthropic-version": "2023-06-01"}
        if cfg.get("api_key"):
            headers["x-api-key"] = cfg["api_key"]
        return f"{base}/v1/models?limit=1000", headers
    return f"{base}/models", {"Authorization": f"Bearer {cfg['api_key']}"} if cfg.get("api_key") else {}


def list_models(cfg: dict, timeout: float = 15) -> list[dict]:
    """Models offered by the provider (GET /models), newest first when the provider says so.

    Returns [{"id", "label"}]. Raises LLMError with a readable message (never the API key).
    """
    url, headers = _models_request(cfg)
    name = cfg.get("name") or "The provider"
    try:
        with httpx.Client(timeout=timeout, transport=_transport) as client:
            r = client.get(url, headers=headers)
    except httpx.TimeoutException:
        raise LLMError(f"{name} timed out") from None
    except httpx.HTTPError as e:
        raise LLMError(f"{name} not reachable: {e.__class__.__name__}") from None
    except (httpx.InvalidURL, ValueError):  # e.g. UnicodeError: a host name IDNA cannot encode
        raise LLMError(f"{name}: invalid address") from None
    if r.status_code != 200:
        raise status_error(name, r.status_code, r.text, cfg.get("api_key"))
    try:
        items = r.json().get("data") or []
    except (ValueError, AttributeError):
        raise LLMError(f"{name} returned an unexpected model list") from None
    out, seen = [], set()
    for m in items:
        mid = m.get("id") if isinstance(m, dict) else None
        if not isinstance(mid, str) or not mid or mid in seen:
            continue
        seen.add(mid)
        label = m.get("display_name") if isinstance(m.get("display_name"), str) else None
        out.append({"id": mid, "label": f"{label} ({mid})" if label and label != mid else mid, "created": m.get("created_at") or m.get("created"),
                    **_limits(m)})
    # Newest first when dates are given (Anthropic, OpenAI), otherwise alphabetical.
    out.sort(key=lambda m: m["id"])
    out.sort(key=lambda m: str(m["created"] or ""), reverse=True)
    return [{k: m[k] for k in ("id", "label", "context_window", "max_output") if k in m} for m in out]


def model_limits(cfg: dict, model: str, timeout: float = 10) -> dict:
    """A model's limits when the model list does not give them (0.9.12): Ollama's /api/show.

    Returns {"context_window", "source"} or {} when the provider does not say. Ollama serves a model with
    its own context size (num_ctx, OLLAMA_CONTEXT_LENGTH) which can be much lower than the model's
    maximum: a num_ctx set on the model wins ("ollama"); else the model's maximum ("ollama_max"),
    which the page asks to check."""
    base = cfg["base_url"].rstrip("/")
    if base.endswith("/v1"):
        base = base[:-3]
    try:
        with httpx.Client(timeout=timeout, transport=_transport) as client:
            r = client.post(f"{base}/api/show", json={"model": model})
        data = r.json() if r.status_code == 200 else {}
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    m = re.search(r"(?m)^\s*num_ctx\s+(\d+)", data.get("parameters") or "")
    if m and int(m.group(1)) > 0:
        return {"context_window": int(m.group(1)), "source": "ollama"}
    info = data.get("model_info") or {}
    for k, v in info.items() if isinstance(info, dict) else ():
        if k.endswith(".context_length") and _int(v):
            return {"context_window": v, "source": "ollama_max"}
    return {}


def _int(v) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else None


def _limits(m: dict) -> dict:
    """What the provider says of a model's limits (0.9.10), when it says it:
    Anthropic: max_input_tokens (the context window) and max_tokens (the most it writes);
    vLLM and SGLang: max_model_len (one window for reading and writing); some servers: context_length."""
    out = {}
    cw = _int(m.get("max_input_tokens")) or _int(m.get("max_model_len")) or _int(m.get("context_length"))
    if cw:
        out["context_window"] = cw
    mo = _int(m.get("max_tokens"))
    if mo:
        out["max_output"] = mo
    return out


def ping(cfg: dict, timeout: float = 5) -> tuple[bool, str]:
    """Cheap reachability and key check for the status page: lists models, generates nothing."""
    url, headers = _models_request(cfg)
    try:
        with httpx.Client(timeout=timeout, transport=_transport) as client:
            r = client.get(url, headers=headers)
    except httpx.HTTPError as e:
        return False, f"not reachable: {e.__class__.__name__}"
    except (httpx.InvalidURL, ValueError):  # e.g. UnicodeError: a host name IDNA cannot encode
        return False, "invalid address"
    if r.status_code == 200:
        return True, cfg["model"]
    return False, str(status_error(cfg["name"], r.status_code, r.text, cfg["api_key"]))


def call_with_failover(primary: dict | None, fallback: dict | None, system: str, turns: list[Turn]) -> tuple[LLMReply, dict, int]:
    """Try the primary, then the fallback. Returns (reply, provider used, latency ms)."""
    errors = []
    for cfg in (primary, fallback):
        if cfg is None:
            continue
        t0 = time.perf_counter()
        try:
            reply = call_provider(cfg, system, turns)
            # The models that failed before this one, for the logs (the answer still came).
            return reply, {**cfg, "_failed": [f for f in errors]} if errors else cfg, round((time.perf_counter() - t0) * 1000)
        except LLMRefusal:
            raise  # the model's choice: another model is not asked, and the caller says it was declined
        except LLMError as e:
            _log.warning("LLM %s failed: %s", cfg["name"], e)
            errors.append(str(e))
            if not e.retryable:
                break
    if not errors:
        raise LLMError("No LLM is configured. A Super Admin must add one in AI providers.", retryable=False, public=True)
    raise LLMError("; ".join(errors))
