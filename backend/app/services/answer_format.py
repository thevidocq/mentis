"""The answer as the model returns it: blocks of statements, each statement with its own sources.

The model replies with JSON (prompts.OUTPUT):

    {"blocks": [
        {"type": "paragraph", "sentences": [{"text": "...", "cite": [2]}]},
        {"type": "heading", "text": "Triage"},
        {"type": "item", "level": 1, "numbered": true, "sentences": [{"text": "...", "cite": [1]}]},
        {"type": "code", "code": "Get-Process", "cite": [1]},
        {"type": "table", "columns": ["Priority", "Time"], "rows": [{"cells": ["P1", "15 min"], "cite": [2]}]}
     ],
     "not_found": false, "followups": [], "title": null}

Each statement says which passages it comes from, so the check never has to guess which sentence a
citation belongs to. The chat still gets Markdown: `render` writes it, one statement after another
with its citations, exactly as the check reads them (answer_check.units.from_blocks).

A reply in the older shape ({"answer": "<Markdown>"}) or that is not JSON at all is kept as
Markdown and checked as such (answer_check.units.split): a weak model that ignores the format still
answers.
"""

import json
import re
from dataclasses import asdict, dataclass, field

_CITE = re.compile(r"\[(\d{1,3})\](?!\()")       # "[2]", not a Markdown link "[42](https://...)"
_GROUPED = re.compile(r"\[(\d{1,3}(?:\s*,\s*\d{1,3})+)\](?!\()")
_END = ".;:!?"
MAX_LEVEL = 3
INDENT = "    "  # a nested item, as the chat reads it (components/Markdown.tsx)


@dataclass
class Sentence:
    text: str
    cite: list[int] = field(default_factory=list)
    # The sentence of answer rule 4 saying what the documentation does not cover, marked by the model
    # ("missing": true): the check knows it from the flag, not from its wording. Only without a cite.
    missing: bool = False


@dataclass
class Row:
    cells: list[str]
    cite: list[int] = field(default_factory=list)


@dataclass
class Block:
    type: str                                   # paragraph | heading | item | code | table
    sentences: list[Sentence] = field(default_factory=list)  # paragraph, heading, item
    level: int = 1                              # item: 1 to MAX_LEVEL
    numbered: bool = False                      # item
    code: str = ""                              # code
    cite: list[int] = field(default_factory=list)  # code
    columns: list[str] = field(default_factory=list)  # table
    rows: list[Row] = field(default_factory=list)       # table


@dataclass
class Reply:
    blocks: list[Block] | None          # None: no blocks, `markdown` is the answer
    markdown: str = ""
    not_found: bool = False
    followups: list = field(default_factory=list)
    title: str | None = None
    cut: bool = False                   # the JSON ends early: the model hit its token limit


# --- Reading the model's reply ---------------------------------------------------------------

def parse(text: str) -> Reply | None:
    """The reply as blocks, or as Markdown in the older {"answer": ...} shape; None if neither."""
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    for candidate in (cleaned, cleaned[cleaned.find("{"): cleaned.rfind("}") + 1] if "{" in cleaned else ""):
        try:
            # strict=False: many models put raw line breaks inside strings.
            data = json.loads(candidate, strict=False)
        except (ValueError, TypeError):
            continue
        reply = _reply_of(data)
        if reply is not None:
            return reply
    embedded = _embedded(cleaned)
    if embedded is not None:
        return embedded
    return _partial(cleaned)


BLOCK_TYPES = {"paragraph", "heading", "item", "code", "table"}


def _reply_of(data) -> Reply | None:
    """A decoded JSON value as a reply: the object of the format, or a bare list of its blocks
    (some models drop the {"blocks": ...} wrapper)."""
    if isinstance(data, dict):
        return _from_dict(data)
    if isinstance(data, list) and data and all(isinstance(b, dict) and b.get("type") in BLOCK_TYPES for b in data):
        return Reply(blocks=blocks_of(data))
    return None


def _embedded(text: str) -> Reply | None:
    """The reply written inside other text: some models write the answer as prose and then the same
    answer as JSON ("Il jump host è ... [{"type": "paragraph", ...}]"). Every '{' or '[' is tried as
    the start of a complete JSON value (JSONDecoder.raw_decode, the standard way to pull a JSON value
    out of mixed text); the longest value shaped like a reply wins and the text around it, the same
    answer once more, is dropped (0.8.7)."""
    dec, best, best_len, pos = json.JSONDecoder(strict=False), None, 0, 0
    while True:
        starts = [i for i in (text.find("{", pos), text.find("[", pos)) if i >= 0]
        if not starts:
            break
        start = min(starts)
        try:
            data, end = dec.raw_decode(text, start)
        except ValueError:
            pos = start + 1
            continue
        reply = _reply_of(data)
        if reply is not None and end - start > best_len:
            best, best_len = reply, end - start
        pos = end if reply is not None else start + 1
    return best


_META_LINE = re.compile(r"^\s*[_*`]*(followups|not_found|title)[_*`]*\s*[:=]\s*(.*?)\s*$", re.I)


_EMPTY_FENCE = re.compile(r"^```[\w-]*[ \t]*\n\s*```[ \t]*$", re.M)


def loose(text: str) -> Reply:
    """A reply that is not JSON (a weak model wrote Markdown and put the fields as lines at the end:
    "_followups: []"): the Markdown without those lines, and the followups they list."""
    lines = (text or "").strip().split("\n")
    meta: dict[str, str] = {}
    while lines and (m := _META_LINE.match(lines[-1]) or (None if lines[-1].strip() else True)):
        if m is not True:
            meta[m.group(1).lower()] = m.group(2)
        lines.pop()
    followups = []
    if "followups" in meta:
        try:
            value = json.loads(meta["followups"])
            followups = [f for f in value if isinstance(f, str)] if isinstance(value, list) else []
        except ValueError:
            followups = []
    markdown = _EMPTY_FENCE.sub("", "\n".join(lines)).strip()  # "```json\n```": nothing to show
    return Reply(blocks=None, markdown=markdown, followups=followups,
                 not_found=meta.get("not_found", "").strip().lower() == "true")


def _from_dict(data: dict, cut: bool = False) -> Reply | None:
    flag = data.get("not_found")
    if isinstance(flag, str):  # weak models write "false" / "true"
        flag = flag.strip().lower() in ("true", "yes", "1")
    meta = {"not_found": bool(flag), "followups": data.get("followups") if isinstance(data.get("followups"), list) else [],
            "title": data.get("title") if isinstance(data.get("title"), str) else None, "cut": cut}
    if isinstance(data.get("blocks"), list):
        return Reply(blocks=blocks_of(data["blocks"]), **meta)
    if isinstance(data.get("answer"), str):
        return Reply(blocks=None, markdown=data["answer"], **meta)
    return None


def _partial(text: str) -> Reply | None:
    """A reply cut at the token limit: the blocks complete before the cut (a block cut in half is
    dropped), or the "answer" string of the older shape up to the cut."""
    m = re.search(r'"blocks"\s*:\s*\[', text)
    if m:
        dec, pos, found = json.JSONDecoder(strict=False), m.end(), []
        while True:
            while pos < len(text) and text[pos] in " \t\r\n,":
                pos += 1
            if pos >= len(text) or text[pos] == "]":
                break
            try:
                obj, pos = dec.raw_decode(text, pos)
            except ValueError:
                break
            found.append(obj)
        closed = pos < len(text) and text[pos] == "]"
        flag = re.search(r'"not_found"\s*:\s*"?(true|false)', text, re.IGNORECASE)
        return Reply(blocks=blocks_of(found), not_found=bool(flag) and flag.group(1).lower() == "true", cut=not closed)
    m = re.search(r'\{\s*"answer"\s*:\s*"((?:[^"\\]|\\.)*)("\s*[,}])?', text, re.DOTALL)
    if m is None:
        return None
    raw = re.sub(r"\\(u[0-9a-fA-F]{0,3})?$", "", m.group(1))  # drop an escape cut in half
    try:
        answer = json.loads(f'"{raw}"', strict=False)
    except ValueError:
        return None
    flag = re.search(r'"not_found"\s*:\s*"?(true|false)', text, re.IGNORECASE)
    return Reply(blocks=None, markdown=answer, not_found=bool(flag) and flag.group(1).lower() == "true", cut=not m.group(2))


def _cites(value) -> list[int]:
    """[2], 2, "2", "[2][5]", "2, 5": the passage numbers, in order, once each."""
    if isinstance(value, bool):
        return []
    if isinstance(value, int):
        items = [value]
    elif isinstance(value, str):
        items = [int(n) for n in re.findall(r"\d{1,3}", value)]
    elif isinstance(value, list):
        items = [n for v in value for n in _cites(v)]
    else:
        return []
    return list(dict.fromkeys(n for n in items if n > 0))


def _sentence(raw) -> Sentence | None:
    if isinstance(raw, str):
        raw = {"text": raw}
    if not isinstance(raw, dict):
        return None
    text = raw.get("text", raw.get("t"))
    if not isinstance(text, str):
        return None
    cite = _cites(raw.get("cite", raw.get("cites", raw.get("c"))))
    # A citation written in the text all the same ("... 15 minutes [2]") belongs to the statement.
    text = _GROUPED.sub(lambda m: "".join(f"[{n.strip()}]" for n in m.group(1).split(",")), text)
    cite += [int(n) for n in _CITE.findall(text) if int(n) not in cite]
    text = re.sub(r"\s+([.;:!?,])", r"\1", " ".join(_CITE.sub("", text).split()))  # "Rossi [1]." -> "Rossi."
    missing = raw.get("missing") is True and not cite
    return Sentence(text, cite, missing) if text.strip(" " + _END) else None


def _sentences(raw: dict) -> list[Sentence]:
    items = raw.get("sentences", raw.get("text"))
    if isinstance(items, str):
        items = [{"text": items, "cite": raw.get("cite", raw.get("cites"))}]
    if not isinstance(items, list):
        return []
    return [s for s in (_sentence(x) for x in items) if s is not None]


_TYPES = {"paragraph": "paragraph", "p": "paragraph", "text": "paragraph",
          "heading": "heading", "h": "heading", "title": "heading",
          "item": "item", "li": "item", "step": "item", "bullet": "item",
          "code": "code", "table": "table"}


def _kind(b: dict) -> str | None:
    """The block's type. A type the format does not have but that carries text ("lead", "note",
    "h3", "subheading") is a paragraph or a heading: dropping it lost the answer's first sentence
    ("a ransomware is a P1") and left only its steps."""
    name = str(b.get("type", "")).strip().lower()
    if name in _TYPES:
        return _TYPES[name]
    if re.fullmatch(r"h\d|.*(?:head|title).*", name):
        return "heading"
    return "paragraph" if b.get("sentences") is not None or isinstance(b.get("text"), str) else None


def _flat(raw: list) -> list:
    """A list block with its items inside ({"type": "list", "numbered": true, "items": [...]}) as the
    item blocks of the format."""
    out = []
    for b in raw:
        if isinstance(b, dict) and isinstance(b.get("items"), list) and str(b.get("type", "")).lower() in _LISTS:
            numbered = b.get("numbered") is True or str(b.get("type", "")).lower() in ("ol", "ordered", "steps")
            for it in b["items"]:
                item = dict(it) if isinstance(it, dict) else {"text": it}
                out.append({**item, "type": "item", "numbered": item.get("numbered", numbered)})
        else:
            out.append(b)
    return out


_LISTS = ("list", "ol", "ul", "ordered", "bullets", "steps")


def blocks_of(raw: list) -> list[Block]:
    """The model's blocks, checked and tidied: empty blocks are dropped."""
    out: list[Block] = []
    for b in _flat(raw):
        if not isinstance(b, dict):
            continue
        kind = _kind(b)
        if kind in ("paragraph", "heading", "item"):
            sentences = _sentences(b)
            if not sentences:
                continue
            if kind == "heading":  # a heading is one line: its sentences joined, its sources kept
                sentences = [Sentence(" ".join(s.text for s in sentences),
                                      list(dict.fromkeys(n for s in sentences for n in s.cite)))]
            level = b.get("level", 1)
            level = min(max(int(level), 1), MAX_LEVEL) if isinstance(level, int | float) and not isinstance(level, bool) else 1
            out.append(Block(kind, sentences, level=level, numbered=b.get("numbered") is True))
        elif kind == "code":
            code = b.get("code", b.get("text"))
            if isinstance(code, str) and code.strip():
                out.append(Block("code", code=code.strip("\n").replace("```", "'''"), cite=_cites(b.get("cite", b.get("cites")))))
        elif kind == "table":
            table = _table(b)
            if table is not None:
                out.append(table)
    return out


def _cell(value) -> str:
    return " ".join(str(value).replace("|", "/").split()) if value is not None else ""


def _table(b: dict) -> Block | None:
    columns = b.get("columns", b.get("header"))
    if not isinstance(columns, list) or not columns:
        return None
    columns = [_CITE.sub("", _cell(c)).strip() for c in columns]
    rows = []
    for r in b.get("rows") or []:
        cells, cite = (r.get("cells"), r.get("cite", r.get("cites"))) if isinstance(r, dict) else (r, None)
        if not isinstance(cells, list) or not any(_cell(c) for c in cells):
            continue
        cells = [_cell(c) for c in cells][:len(columns)]
        cells += [""] * (len(columns) - len(cells))
        cite = _cites(cite) + [int(n) for c in cells for n in _CITE.findall(c)]
        rows.append(Row([_CITE.sub("", c).strip() for c in cells], list(dict.fromkeys(cite))))
    return Block("table", columns=columns, rows=rows) if rows else None


def texts(blocks: list[Block], fn) -> None:
    """Applies `fn` to every text the User will read (statements, code, cells), in place."""
    for b in blocks:
        for s in b.sentences:
            s.text = fn(s.text)
        if b.type == "code":
            b.code = fn(b.code)
        for r in b.rows:
            r.cells = [fn(c) for c in r.cells]
        b.columns = [fn(c) for c in b.columns]


def keep_cites(blocks: list[Block], valid) -> None:
    """Drops passage numbers that do not exist (`valid(n)` is False)."""
    for b in blocks:
        for s in [*b.sentences, *b.rows]:
            s.cite = [n for n in s.cite if valid(n)]
        b.cite = [n for n in b.cite if valid(n)]


# --- Writing the Markdown the chat shows -----------------------------------------------------

def marks(cite: list[int]) -> str:
    return "".join(f"[{n}]" for n in cite)


def _sentence_parts(s: Sentence) -> tuple[str, int, int]:
    """(Markdown, start, end of the sentence's own words in it): the citation goes before the closing stop."""
    if not s.cite:
        return s.text, 0, len(s.text)
    body = s.text.rstrip()
    stop = ""
    while body and body[-1] in _END:
        stop, body = body[-1] + stop, body[:-1]
    body = body.rstrip()
    return f"{body} {marks(s.cite)}{stop}", 0, len(body)


def sentence_md(s: Sentence) -> str:
    """"primo contatto entro 15 minuti [2]." - the citation before the closing stop, as the chat shows it."""
    return _sentence_parts(s)[0]


def _line_parts(b: Block, key: str) -> tuple[str, list[tuple[str, int, int]]]:
    out, spans, at = [], [], 0
    for j, s in enumerate(b.sentences):
        if j:
            out.append(" ")
            at += 1
        md, a, e = _sentence_parts(s)
        spans.append((f"{key}s{j}", at + a, at + e))
        out.append(md)
        at += len(md)
    return "".join(out), spans


def line_md(b: Block) -> str:
    return " ".join(sentence_md(s) for s in b.sentences)


def _row_parts(cells: list[str], cite: list[int], key: str) -> tuple[str, list[tuple[str, int, int]]]:
    cells = list(cells)
    ends = [len(c) for c in cells]
    if cite:
        if cells and cells[-1]:
            md, _, e = _sentence_parts(Sentence(cells[-1], cite))
            cells[-1], ends[-1] = md.strip(), e
        elif cells:
            cells[-1], ends[-1] = marks(cite), 0
    out, spans, at = "| ", [], 2
    for j, c in enumerate(cells):
        if j:
            out += " | "
            at += 3
        spans.append((f"{key}c{j}", at, at + ends[j]))
        out += c
        at += len(c)
    return out + " |", spans


def row_md(row: Row) -> str:
    return _row_parts(row.cells, row.cite, "")[0]


def render(blocks: list[Block]) -> str:
    """The Markdown the chat shows. Items in a row form one list; everything else is its own block."""
    return render_spans(blocks)[0]


def render_spans(blocks: list[Block]) -> tuple[str, dict[str, tuple[int, int]]]:
    """The Markdown the chat shows and where each piece of it is (0.10.0): "b3s1" (block 3, sentence
    1), "b2r0c1" (table at block 2, row 0, cell 1; "h" for the header row) -> (start, end) of its words
    in the text. The answer check marks a statement at its place: nothing is searched in the text."""
    out: list[str] = []
    spans: dict[str, tuple[int, int]] = {}
    at = 0

    def add(text: str, parts: list[tuple[str, int, int]] = (), offset: int = 0) -> None:
        nonlocal at
        if out:
            at += 1  # the "\n" joining the pieces
        for key, a, e in parts:
            spans[key] = (at + offset + a, at + offset + e)
        out.append(text)
        at += len(text)

    numbers: dict[int, int] = {}
    prev = None
    in_list = False  # a code block between two items keeps the list going: steps 1, 2, 3, not 1, 1, 2
    for k, b in enumerate(blocks):
        key = f"b{k}"
        if b.type == "item":
            if not in_list:
                numbers = {}
            in_list = True
            numbers = {lv: n for lv, n in numbers.items() if lv <= b.level}
            numbers[b.level] = numbers.get(b.level, 0) + 1
            marker = f"{numbers[b.level]}." if b.numbered else "-"
            text, parts = _line_parts(b, key)
            lead = f"{INDENT * (b.level - 1)}{marker} "
            gap = "" if prev is not None and prev.type == "item" else ("\n" if out else "")
            add(gap + lead + text, parts, len(gap) + len(lead))
        else:
            in_list = in_list and b.type == "code"
            gap = "\n" if out else ""
            if b.type == "heading":
                text, parts = _line_parts(b, key)
                add(gap + "### " + text, parts, len(gap) + 4)
            elif b.type == "code":
                add(gap + f"```\n{b.code}\n```")
            elif b.type == "table":
                head, hp = _row_parts(b.columns, [], f"{key}h")
                add(gap + head, hp, len(gap))
                add("|" + "---|" * len(b.columns))
                for i, r in enumerate(b.rows):
                    line, rp = _row_parts(r.cells, r.cite, f"{key}r{i}")
                    add(line, rp)
            else:
                text, parts = _line_parts(b, key)
                add(gap + text, parts, len(gap))
        prev = b
    full = "\n".join(out)
    lead = len(full) - len(full.lstrip())
    text = full.strip()
    return text, {k: (a - lead, e - lead) for k, (a, e) in spans.items() if 0 <= a - lead <= e - lead <= len(text)}


# --- A source corrected by the check (0.10.1) -------------------------------------------------

_AT = re.compile(r"b(\d+)(?:s(\d+)|r(\d+))?")


def recite(blocks: list[Block], at: str, cite: list[int]) -> list[int] | None:
    """Gives the statement at `at` (answer_check Unit.at: "b3s1" a sentence, "b2r0" a table row, "b4"
    a code block) the sources `cite`; its old ones, or None when `at` names no such statement (a
    table header has no sources of its own). A sentence that said what is not documented and now
    cites its fact is no longer marked "missing"."""
    m = _AT.fullmatch(at or "")
    if not m or not cite:
        return None
    k = int(m.group(1))
    if k >= len(blocks):
        return None
    b = blocks[k]
    if m.group(2) is not None and b.type in ("paragraph", "heading", "item") and int(m.group(2)) < len(b.sentences):
        s = b.sentences[int(m.group(2))]
        old, s.cite, s.missing = s.cite, list(cite), False
        return old
    if m.group(3) is not None and b.type == "table" and int(m.group(3)) < len(b.rows):
        r = b.rows[int(m.group(3))]
        old, r.cite = r.cite, list(cite)
        return old
    if m.group(2) is None and m.group(3) is None and b.type == "code":
        old, b.cite = b.cite, list(cite)
        return old
    return None


def missing(blocks: list[Block]) -> list[str]:
    """The sentences saying what the documentation does not cover ("missing"), in answer order."""
    return [s.text for b in blocks if b.type in ("paragraph", "heading", "item") for s in b.sentences
            if s.missing and s.text.strip()]


def cited_order(text: str) -> list[int]:
    """The passage numbers a rendered answer cites, in order of first use (as its Sources list them)."""
    return list(dict.fromkeys(int(n) for n in _CITE.findall(text or "")))


# --- Kept with the answer's check, for replaying it later (answer_check.replay) -----------------

def dump(blocks: list[Block]) -> list[dict]:
    return [asdict(b) for b in blocks]


def load(data: list[dict]) -> list[Block]:
    out = []
    for d in data or []:
        d = dict(d)
        d["sentences"] = [Sentence(**s) for s in d.get("sentences") or []]
        d["rows"] = [Row(**r) for r in d.get("rows") or []]
        out.append(Block(**d))
    return out
