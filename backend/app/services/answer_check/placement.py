"""Where each finding of the check is in the answer the chat shows (0.10.0).

An answer in blocks is rendered to Markdown by answer_format.render_spans, which also says where each
sentence, table row and cell is in that text. Each issue of a statement carries the statement's place
("b3s1", "b2r0"); here it gets the exact character ranges to underline ("spans"): the value inside its
own sentence or cell, else the whole statement (every cell of a row). Nothing is searched across the
answer, so a finding is never underlined at another occurrence of the same words.

Without blocks (a reply in Markdown, an answer saved before 0.10.0), or when the text shown is not the
rendered blocks, issues keep no spans and the chat finds their text as before.
"""

import re

from app.services import answer_format

_ROW = re.compile(r"^(b\d+)(r\d+|h)$")
_WORD = re.compile(r"[\w]")


def _in_span(content: str, a: int, e: int, value: str) -> tuple[int, int] | None:
    """The value inside content[a:e], on word edges (a "5" is not the 5 of "15")."""
    if not value:
        return None
    at = content.find(value, a, e)
    while at >= 0 and at + len(value) <= e:
        before = content[at - 1] if at > a else ""
        after = content[at + len(value)] if at + len(value) < e else ""
        edge_l = not (_WORD.match(value[0]) and before and _WORD.match(before))
        edge_r = not (_WORD.match(value[-1]) and after and _WORD.match(after))
        if edge_l and edge_r:
            return at, at + len(value)
        at = content.find(value, at + 1, e)
    return None


def place(issues: list[dict], blocks_data, content: str) -> list[dict]:
    if not issues or not blocks_data:
        return issues
    try:
        text, spans = answer_format.render_spans(answer_format.load(blocks_data))
    except Exception:  # noqa: BLE001 - placement only helps the display
        return issues
    if not content.startswith(text):
        return issues  # the text shown is not the rendered blocks: leave it to the chat's search
    out = []
    for i in issues:
        at = i.get("at")
        if not at:
            out.append(i)
            continue
        value = i.get("text") if i.get("kind") == "value" else None
        m = _ROW.match(at)
        if m:
            cells = sorted((k, v) for k, v in spans.items() if k.startswith(f"{at}c"))
            cells = [v for _, v in cells if v[1] > v[0]]
            found = next((x for x in (_in_span(content, a, e, value) for a, e in cells) if x), None) if value else None
            got = [list(found)] if found else [list(c) for c in cells]
        elif at in spans:
            a, e = spans[at]
            found = _in_span(content, a, e, value) if value else None
            got = [list(found)] if found else ([[a, e]] if e > a else [])
        else:
            got = []  # a code block: shown as written, never marked inside (its line under the answer stays)
        out.append({**i, "spans": got} if got else i)
    return out
