from dataclasses import dataclass


class LLMError(RuntimeError):
    """A provider failed. `retryable` means another provider may succeed (network, 5xx, timeout, 429).

    `public` marks a message safe to show to Users and Tenant Admins (no URL, no provider reply).
    """

    def __init__(self, message: str, retryable: bool = True, public: bool = False):
        super().__init__(message)
        self.retryable = retryable
        self.public = public


class LLMRefusal(LLMError):
    """The model declined to answer (the provider says so: Anthropic "refusal", OpenAI "content_filter").
    Not a failure of the provider: no other model is tried, and the User is told it was declined (0.10.5)."""

    def __init__(self, message: str):
        super().__init__(message, retryable=False, public=False)


@dataclass
class Turn:
    role: str  # user | assistant
    content: str


@dataclass
class LLMReply:
    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    stop: str | None = None  # why the model stopped, as the provider says it (end_turn, max_tokens, refusal, length...)


def redact(text: str, secret: str | None) -> str:
    """Remove an API key that an endpoint echoed back (some proxies and compatible servers do):
    error messages reach the chat, the logs and the status page."""
    return text.replace(secret, "[redacted]") if secret and len(secret) >= 4 else text


import re as _re

# How providers say that a request is longer than the model can read (Anthropic, OpenAI, vLLM, Ollama...).
CONTEXT_FULL = _re.compile(r"context[ _-]?(length|window)|maximum context|prompt is too long|too many tokens|max_model_len|"
                           r"input (is )?too long|exceeds? the (model'?s? )?(maximum|context)", _re.IGNORECASE)


def status_error(provider: str, status: int, body: str, secret: str | None = None) -> LLMError:
    # 400/401/403/404: our configuration is wrong; a fallback provider might still work, but say clearly why.
    body = redact(body, secret)  # before cutting, so no part of the key survives
    body = _page_title(body) or body  # a proxy's HTML error page (Cloudflare, nginx): its title, not its markup
    hint = {401: "invalid API key", 402: "no credit or subscription for the API", 403: "access denied", 404: "wrong URL or model", 429: "rate limited"}.get(status, "")
    if CONTEXT_FULL.search(body):  # 0.9.12: say what to check, whatever the provider's wording
        hint = "the request does not fit the model's context window: check Context window in AI providers"
    msg = f"{provider} answered {status}{f' ({hint})' if hint else ''}: {body[:200]}"
    return LLMError(msg, retryable=True)


def _page_title(body: str) -> str | None:
    """An HTML error page reduced to its title, e.g. "HTML page: example.com | 504: Gateway time-out"."""
    if "<html" not in body[:2000].lower():
        return None
    found = _re.search(r"<title[^>]*>(.*?)</title>", body, _re.IGNORECASE | _re.DOTALL)
    title = " ".join(found.group(1).split()) if found else ""
    return f"HTML page: {title[:150]}" if title else "HTML page"

