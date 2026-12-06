"""The API key behind the current request, or behind an answer written in the background (0.11.0).

Set by the API-key dependency; every log event written meanwhile records the key, so the logs tell
an action done through a key from one done in the app by the key's creator.
"""

from contextvars import ContextVar

current: ContextVar[dict | None] = ContextVar("mentis_api_key", default=None)


def tag(key) -> dict:
    return {"id": str(key.id), "name": key.name, "prefix": key.prefix}
