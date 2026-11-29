"""Names people type (customers, users, chats, providers, integrations): shown to other people, so
they must look like what they are. Invisible format characters (right-to-left overrides, zero-width
spaces, tags) and control characters are dropped, white space is collapsed: "Acme‮" or "Acme​"
can no longer pass for "Acme"."""

import re
import unicodedata
from typing import Annotated

from pydantic import BeforeValidator


def clean_name(value: object) -> object:
    if not isinstance(value, str):
        return value
    kept = []
    for ch in value:
        cat = unicodedata.category(ch)
        if ch == "‍" or (cat not in ("Cf", "Cc", "Cs", "Co") or ch in "\t\n"):
            kept.append(ch)
    return re.sub(r"\s+", " ", "".join(kept)).strip()


def clean_optional(value: object) -> object:
    return None if value is None else clean_name(value)


# A cleaned name: length limits on the field count what is left.
Name = Annotated[str, BeforeValidator(clean_name)]
