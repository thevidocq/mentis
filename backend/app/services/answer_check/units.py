"""Statements of an answer: the units both checks work on.

An answer in blocks (services/answer_format.py) gives its statements directly, each with the
passages it cites: `from_blocks`. An answer in Markdown (a model that ignored the block format) is
read as the chat renders it: `split`.

In Markdown, every line the User sees becomes a unit, so nothing shown escapes the check:
- a paragraph (its lines joined, as the chat shows them) or a list item, split at sentence ends; a
  heading (`#` to `###`, or a bold line standing alone);
- a code block (fenced with three backticks), as one unit: commands are what Users copy;
- a table row, as one unit (the header row is an introduction).
Blocks are recognised exactly as the chat renders them (components/Markdown.tsx): a code block opens
and closes on a line starting with three backticks; a table row starts and ends with "|". Text the
chat shows as prose (a "~~~" line, an indented fence, "| a" without a closing pipe) is checked as prose.

Each unit keeps its raw Markdown (to find it again in the text for highlighting) and the passage
numbers it cites. A unit without a citation takes the citations of its parent: the item it is nested
under, the heading or lead line above it ("The procedure is [2]:"), or the lead line of a code block
or a table (else the other rows of its table, else every passage the answer cites). A sentence of a
cited line without its own citation takes its parent's (the lead line of its list); with no cited
parent, the citation of a later sentence of the same line (an item cited once at its end). Either
way its values are checked against that passage, and words not in it make it uncited. A line with items, code or a table under it is an
introduction ("intro"): checked for the facts it states, against the passages its items cite.
"""

import re
from dataclasses import dataclass, field

_CITE = re.compile(r"\[(\d{1,3})\]")
_NUMBERED = re.compile(r"^\s*\d+[.)]\s+")
_BOLD_LINE = re.compile(r"^\*\*[^*]+\*\*\s*(?:\[\d{1,3}\]\s*)*:?\s*$")
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-ZÀ-ÖØ-Þ*\"“(])")
# Titles and abbreviations do not end a sentence: "il dott. Luca Ferri", "Mr. Smith", "Tel. 0461...".
ABBREVIATION = re.compile(r"(?i)(?:^|[\s(])(?:dott|dott\.ssa|dr|prof|ing|sig|sigg|sig\.ra|avv|geom|rag|mr|mrs|ms|st|nr|no|"
                          r"n|vs|ca|approx|ext|int|tel|fig|art|cap|e\.g|i\.e|cf|rif)\.$")


def sentences(text: str) -> list[str]:
    """`text` split at sentence ends, not after a title or an abbreviation."""
    out: list[str] = []
    for part in _SENT.split(text):
        if out and ABBREVIATION.search(out[-1]):
            out[-1] = f"{out[-1]} {part}"
        else:
            out.append(part)
    return out
_ROW = re.compile(r"^\s*\|.*\|\s*$")            # as the chat: starts and ends with a pipe
_SEPARATOR = re.compile(r"^\s*\|[\s\-:|]+\|\s*$")
BLOCKS = ("code", "row", "rowhead", "skip")    # lines that are not prose


@dataclass
class Unit:
    raw: str                 # Markdown as in the answer, citations removed from the end
    cites: list[int] = field(default_factory=list)
    intro: bool = False      # heads nested items, a code block or a table
    inherited: bool = False  # cites are its parent's (a list item under a cited item or heading)
    scope: list[int] = field(default_factory=list)  # an uncited intro: the passages its items cite
    text: str = ""           # the statement as written in the answer, citations inside it kept
    block: str = ""          # "code" | "row" | "" (prose)
    heading: bool = False    # a heading ("#" or a bold line standing alone)
    item: bool = False       # a list item
    section: str = ""        # the heading above it, as shown ("P3 – Media"): read with it by level 2
    at: str = ""             # where it is in an answer in blocks (0.10.0): "b3s1", "b2r0" (row), "b2h" (header), "b4" (code)
    missing: bool = False    # says what the documentation does not cover (marked by the model, answer_format)

    @property
    def plain(self) -> str:
        return self.raw if self.block == "code" else plain(self.raw)


_BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")
_EM_STAR = re.compile(r"(?<![\w*])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![\w*])")


def plain(md: str) -> str:
    """The text as the User reads it: citations and the Markdown markers the chat renders removed
    (bold, *italic*, inline code), nothing else ("_x_", "svc_backup", "*.exe" and paths keep theirs).
    Inside inline code nothing is a marker: `url="*<dominio>*"` keeps its wildcards."""
    text = re.sub(r"^\s*#{1,6}\s+", "", _CITE.sub("", md))
    parts = re.split(r"(`[^`]*`)", text)  # odd parts: inline code, kept as written
    text = "".join(p[1:-1] if i % 2 else _EM_STAR.sub(r"\1", _BOLD.sub(r"\1", p)) for i, p in enumerate(parts))
    text = text.replace("`", "")
    return re.sub(r"\s+", " ", text).strip()


@dataclass
class _Line:
    text: str        # without list marker, stripped
    indent: int
    kind: str        # "heading" | "numbered" | "bullet" | "para" | "code" | "row" | "rowhead" | "skip"
    cites: list[int]
    table: int = -1  # the table a row belongs to


_HEADING = re.compile(r"^(#{1,3})\s+\S")                 # the chat's headings: # to ###
_ITEM = re.compile(r"^\s*(?:-|\d+\.)\s+")                 # the chat's list items: "-" and "1."
_PARA_STOP = re.compile(r"^(?:#|>|```|\s*\||\s*(?:-|\d+\.)\s)")  # a line that ends a paragraph


def _lines(answer: str) -> list[_Line]:
    """The answer's blocks as the chat builds them (components/Markdown.tsx): a paragraph joins its
    lines with a space, and so does a ">" note, so "Do not\nisolate the host" is one statement, as
    the User reads it; list items, headings, code blocks and table rows are lines of their own."""
    out: list[_Line] = []
    rows = answer.replace("\r", "").split("\n")
    i, table, in_table, head = 0, -1, False, False
    while i < len(rows):
        line = rows[i]
        if not line.strip():
            i += 1
            in_table = False
            continue
        if line.startswith("```"):  # the chat's code block: up to the next line starting with ```
            code = []
            i += 1
            while i < len(rows) and not rows[i].startswith("```"):
                code.append(rows[i])
                i += 1
            i += 1
            body = "\n".join(c.rstrip() for c in code).strip("\n")
            if body.strip():
                out.append(_Line(body, 0, "code", []))
            in_table = False
            continue
        if _ROW.match(line):
            if not in_table:
                table, in_table, head = table + 1, True, True
            i += 1
            if _SEPARATOR.match(line):
                out.append(_Line(line.strip(), 0, "skip", [], table))
                continue
            text = line.strip()
            out.append(_Line(text, 0, "rowhead" if head else "row", [int(n) for n in _CITE.findall(text)], table))
            head = False
            continue
        in_table = False
        if _HEADING.match(line):
            text = line.strip()
            out.append(_Line(text, 0, "heading", [int(n) for n in _CITE.findall(text)]))
            i += 1
            continue
        if line.startswith(">"):
            note = []
            while i < len(rows) and rows[i].startswith(">"):
                note.append(re.sub(r"^>\s?", "", rows[i]))
                i += 1
            text = " ".join(note).strip()
            if text:
                out.append(_Line(text, 0, "para", [int(n) for n in _CITE.findall(text)]))
            continue
        if _ITEM.match(line) or (re.match(r"^ {4}\S", line) and out and out[-1].kind in ("numbered", "bullet")):
            indent = len(line) - len(line.lstrip())
            text = _ITEM.sub("", line).strip()
            kind = "numbered" if _NUMBERED.match(line) else "bullet"
            out.append(_Line(text, indent, kind, [int(n) for n in _CITE.findall(text)]))
            i += 1
            continue
        # A paragraph: this line and the next ones up to a blank line or another block, joined.
        para = [line.strip()]
        i += 1
        while i < len(rows) and rows[i].strip() and not _PARA_STOP.match(rows[i]):
            para.append(rows[i].strip())
            i += 1
        text = " ".join(para)
        kind = "heading" if len(para) == 1 and _BOLD_LINE.match(text) else "para"
        out.append(_Line(text, len(line) - len(line.lstrip()), kind, [int(n) for n in _CITE.findall(text)]))
    return out


def _parent(lines: list[_Line], i: int) -> int | None:
    """The line a unit hangs from, if any: a less indented item (or a numbered item above a bullet
    at the same indent), the heading above, a lead line ending with ":", or, for a code block or a
    table, the prose line right above it."""
    cur = lines[i]
    if cur.kind in ("code", "row", "rowhead", "skip"):
        j = i - 1
        while j >= 0 and cur.table >= 0 and lines[j].table == cur.table:
            j -= 1
        if j < 0 or lines[j].kind in BLOCKS:
            return None
        lead = lines[j]
        # A lead line introduces the block ("Run [1]:", a heading, a cited line); an uncited
        # statement that only happens to stand above it stays a statement of its own.
        if lead.kind == "heading" or lead.cites or _CITE.sub("", lead.text).rstrip().endswith(":"):
            return j
        return None
    for j in range(i - 1, -1, -1):
        r = lines[j]
        if cur.kind == "heading":
            # A heading hangs only from a higher-level "#" heading, never from the previous section.
            if r.kind == "heading" and cur.text.startswith("#") and r.text.startswith("#") \
                    and _level(r.text) < _level(cur.text):
                return j
            continue
        if r.kind == "heading":
            return j
        if r.kind in BLOCKS:
            return None
        if cur.kind == "para":  # a paragraph hangs only from a heading right above it
            return None
        if r.kind == "para":
            return j if _CITE.sub("", r.text).rstrip().endswith(":") and r.indent <= cur.indent else None
        if r.indent < cur.indent or (r.indent == cur.indent and r.kind == "numbered" and cur.kind == "bullet"):
            return j
        # a sibling: keep looking up for the common parent
    return None


def _level(text: str) -> int:
    return len(text) - len(text.lstrip("#"))


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _row_text(line: str, header: list[str] | None = None) -> str:
    """A table row as one statement, each cell with its column name when the header has as many
    cells ("Role: Primary | Contact: Laura Bianchi"): checked in any group, it keeps its meaning."""
    cells = _cells(line)
    if header and len(header) == len(cells):
        return " | ".join(f"{_CITE.sub('', h).strip()}: {c}" if _CITE.sub("", h).strip() else c for h, c in zip(header, cells))
    return " | ".join(cells)


_END = " \t\n\r\f\v.;:!?"


def _trim(text: str) -> str:
    """Without closing punctuation and spaces (str.rstrip: linear, a regex here was quadratic)."""
    return text.strip().rstrip(_END)


def _drop_closing_cites(text: str) -> str:
    """Without the citations that close it ("informed by SMS [1][2]" -> "informed by SMS")."""
    while True:
        m = re.search(r"\[\d{1,3}\]$", text)
        if not m:
            return text
        text = _trim(text[:m.start()])


def split(answer: str) -> list[Unit]:
    lines = _lines(answer)
    parents = [_parent(lines, i) for i in range(len(lines))]
    heads = {p for p in parents if p is not None}
    tables: dict[int, set[int]] = {}  # a table: every passage its rows cite
    for line in lines:
        if line.table >= 0:
            tables.setdefault(line.table, set()).update(line.cites)
    effective: list[list[int]] = []  # each line's own citations, or its parent's
    for i, line in enumerate(lines):
        p = parents[i]
        inherited = effective[p] if p is not None else []
        if line.kind == "row" and not line.cites:
            inherited = sorted(tables.get(line.table, ())) or inherited
        effective.append(line.cites or inherited)
    below: dict[int, set[int]] = {}  # a head line: the passages its items cite (checked in its place)
    for i, p in enumerate(parents):
        if p is not None:
            below.setdefault(p, set()).update(effective[i])
    # Code and table rows citing nothing (not even through their lead line): checked against every
    # passage the answer cites, as their values must come from somewhere the User can open.
    answer_cites = sorted({n for line in lines for n in line.cites})
    headers = {line.table: _cells(line.text) for line in lines if line.kind == "rowhead"}
    units: list[Unit] = []
    for i, line in enumerate(lines):
        if line.kind == "skip":
            continue
        if line.kind == "code":
            units.append(Unit(raw=line.text, cites=list(effective[i] or answer_cites), inherited=True, text=line.text, block="code"))
            continue
        if line.kind in ("row", "rowhead"):
            raw = _CITE.sub("", _row_text(line.text, headers.get(line.table) if line.kind == "row" else None)).strip()
            if not re.search(r"[^\W_]", plain(raw)):
                continue
            if line.kind == "rowhead":
                scope = sorted(tables.get(line.table, ()) | set(effective[i])) or answer_cites
                units.append(Unit(raw=raw, cites=list(line.cites), intro=True, scope=[] if line.cites else scope,
                                  text=line.text, block="row"))
            else:
                units.append(Unit(raw=raw, cites=list(effective[i] or answer_cites), inherited=not line.cites, text=line.text, block="row"))
            continue
        parts = sentences(line.text)
        for k, part in enumerate(parts):
            cites = [int(n) for n in _CITE.findall(part)]
            # Up to the first citation or the end, without closing punctuation: the exact text to find
            # again in the answer for highlighting ("informed by SMS [1]." -> "informed by SMS").
            raw = _CITE.split(part)[0] if _CITE.search(part) and not _CITE.sub("", part.split("[", 1)[-1]).strip(" .;:!?") else _CITE.sub("", part)
            # A heading, or the last sentence of a line with items, code or a table under it.
            intro = line.kind == "heading" or (i in heads and k == len(parts) - 1)
            raw = _trim(raw)
            inherited = False
            if not cites and not line.cites and effective[i]:
                # The whole line hangs from a cited parent.
                cites, inherited = list(effective[i]), True
            elif not cites and line.cites and parents[i] is not None and effective[parents[i]]:
                # A sentence of a cited item without its own citation, under a cited lead line ("La
                # matrice indica [2]:" then "P1 – Critica: … 15 minuti. Se non c'è risposta … [2]."):
                # it takes the lead line's citation, not its neighbours'. Its words must still be in
                # that passage, or it is flagged as uncited.
                cites, inherited = list(effective[parents[i]]), True
            elif not cites and (later := [int(n) for p in parts[k + 1:] for n in _CITE.findall(p)]):
                # No cited parent: the citation of a later sentence of the same line (the model cites
                # once at the end of an item: "Hotel X: Erodotou 42. Nel 2004 ... [1]."); never an
                # earlier one (a sentence added after the citation stays uncited). Its values are
                # checked against that passage; words not in it make it uncited.
                cites, inherited = list(dict.fromkeys(later)), True
            if re.search(r"[^\W_]", plain(raw)):  # anything with a letter or digit ("3", "Y")
                scope = sorted(below.get(i, ())) if intro and not cites else []
                # As written (a citation in the middle kept), up to its closing citations: found
                # verbatim in the answer, so the chat can mark a value inside this statement.
                text = _trim(_drop_closing_cites(_trim(part)))
                units.append(Unit(raw=raw, cites=cites, intro=intro,
                                  inherited=inherited, scope=scope, text=text, heading=line.kind == "heading",
                                  item=line.kind in ("numbered", "bullet")))
    _sections(units)
    return units


def _sections(units: list[Unit]) -> None:
    """Every statement learns the heading it is under, so the checker reads "Channel: ITSM portal"
    under "P3" as said of P3, not of everything."""
    section = ""
    for u in units:
        if u.heading:
            section = u.plain
        else:
            u.section = section


def from_blocks(blocks) -> list[Unit]:
    """The statements of an answer in blocks (answer_format.Block), each with the passages it cites.

    Nothing is guessed from the layout: a statement cites what the model said it comes from. One
    without a source of its own takes its parent's - the heading or lead line ("...:") over its list,
    the item it is nested under, the lead line over a code block or table - or, with no cited parent,
    a later cited sentence of its own block; its words must still be in that passage (level 1), or it
    counts as uncited."""
    from app.services import answer_format as fmt

    answer_cites = sorted({n for b in blocks for x in [*b.sentences, *b.rows] for n in x.cite} | {n for b in blocks for n in b.cite})
    units: list[Unit] = []
    lead: list[int] = []                # the cites of the heading or lead line over the current list
    item_cites: dict[int, list[int]] = {}  # item level -> the cites of the last item at that level
    section, heading_cites = "", []
    for k, b in enumerate(blocks):
        nxt = blocks[k + 1] if k + 1 < len(blocks) else None
        below = _below(blocks, k)
        if b.type == "heading":
            s = b.sentences[0]
            text = _trim(s.text)
            units.append(Unit(raw=text, cites=list(s.cite), intro=True, scope=[] if s.cite else below,
                              text=text, heading=True, at=f"b{k}s0"))
            section, heading_cites = units[-1].plain, list(s.cite)
            lead, item_cites = list(s.cite), {}
            continue
        if b.type in ("paragraph", "item"):
            if b.type == "item":
                parent = item_cites.get(b.level - 1, []) if b.level > 1 else lead
            else:
                parent = heading_cites if k and blocks[k - 1].type == "heading" else []
            heads = nxt is not None and (nxt.type in ("code", "table") or (nxt.type == "item" and (b.type == "paragraph" or nxt.level > b.level)))
            own_all: list[int] = []
            for j, s in enumerate(b.sentences):
                text = _trim(s.text)
                cites, inherited = list(s.cite), False
                if s.missing:
                    pass  # what the documentation lacks: it borrows no source (its values still need one)
                elif not cites and parent:
                    cites, inherited = list(parent), True
                elif not cites:
                    # No cited parent: a later cited sentence of the same block, never an earlier one.
                    later = [n for x in b.sentences[j + 1:] for n in x.cite]
                    if later:
                        cites, inherited = list(dict.fromkeys(later)), True
                intro = heads and j == len(b.sentences) - 1
                units.append(Unit(raw=text, cites=cites, intro=intro, inherited=inherited,
                                  scope=below if intro and not cites else [], text=text,
                                  item=b.type == "item", section=section, missing=s.missing and not cites, at=f"b{k}s{j}"))
                own_all += cites
            own_all = list(dict.fromkeys(own_all))
            if b.type == "item":
                item_cites = {lv: c for lv, c in item_cites.items() if lv < b.level}
                item_cites[b.level] = own_all
            else:
                last = b.sentences[-1]
                lead = list(last.cite) if fmt.line_md(b).rstrip().endswith(":") else []
                item_cites = {}
            continue
        if b.type == "code":
            parent = _lead_of(blocks, k, lead, item_cites)
            units.append(Unit(raw=b.code, cites=list(b.cite or parent or answer_cites), inherited=True, text=b.code,
                              block="code", section=section, at=f"b{k}"))
            continue
        if b.type == "table":
            parent = _lead_of(blocks, k, lead, item_cites)
            rows_cites = sorted({n for r in b.rows for n in r.cite})
            header = "| " + " | ".join(b.columns) + " |"
            units.append(Unit(raw=_row_text(header), cites=[], intro=True, scope=rows_cites or parent or answer_cites,
                              text=header, block="row", section=section, at=f"b{k}h"))
            for i, r in enumerate(b.rows):
                line = fmt.row_md(r)
                units.append(Unit(raw=_CITE.sub("", _row_text(line, b.columns)).strip(),
                                  cites=list(r.cite or rows_cites or parent or answer_cites), inherited=not r.cite,
                                  text=line, block="row", section=section, at=f"b{k}r{i}"))
    return [u for u in units if re.search(r"[^\W_]", u.plain)]


def _below(blocks, k: int) -> list[int]:
    """The passages cited under block k: the items nested in it, or for a heading or lead line, what
    follows up to the next heading (or, after a lead line, the end of its list, code or table)."""
    b, out = blocks[k], []
    for x in blocks[k + 1:]:
        if x.type == "heading":
            break
        if b.type == "item" and (x.type != "item" or x.level <= b.level):
            break
        if b.type == "paragraph" and x.type == "paragraph":
            break
        out += [n for s in [*x.sentences, *x.rows] for n in s.cite] + list(x.cite)
    return sorted(set(out))


def _lead_of(blocks, k: int, lead: list[int], item_cites: dict[int, list[int]]) -> list[int]:
    """The cites of the line right above a code block or table: the lead paragraph, or the item it follows."""
    if not k:
        return []
    prev = blocks[k - 1]
    if prev.type == "item":
        return item_cites.get(prev.level, [])
    if prev.type in ("paragraph", "heading"):
        return list(prev.sentences[-1].cite) or lead
    return []


# "Not documented" and the like: a statement about what the passages lack, not a fact to check
# (the answer must say what is missing, rule 4 of the answering prompt).
_ABSENCE = re.compile(
    r"(?i)\b(?:non (?:c'è|c’è|ci sono|è|sono|viene|vengono|risulta|risultano) (?:alcuna |nessuna |nessun )?"
    r"(?:documentazione|documentat|indicat|specificat|riportat|descritt|previst|menzionat|presente|presenti)"
    r"|la documentazione\b[^.;:]{0,40}?\bnon\b|nessuna (?:documentazione|procedura|indicazione|informazione)"
    r"|non (?:è|sono) (?:indicat|specificat|documentat)\w*"
    r"|(?:is|are) not (?:documented|covered|specified|described|mentioned|given|listed)"
    r"|no (?:documentation|procedure|information|steps?) (?:on|about|for|is|are)"
    r"|the (?:documentation|passages|sources) (?:do|does) not)")


# The line the answering rules ask for when only the General Knowledge Base answers ("Riporto la
# procedura generale della General Knowledge Base", "This is the general procedure"): it says where the
# answer comes from, not a fact. Read after the source names are blanked (no digits, short).
SOURCE_NOTE = re.compile(
    r"(?i)^(?:ti |vi |le |la )?(?:riporto|ecco|segue|seguono|di seguito|here is|below is|this is|the following is|following)\b"
    r"[^.:;]{0,40}\b(?:procedur\w*|indicazion\w*|guidance|practices?|best practice|playbook)\b[^.:;]{0,15}\bgeneral\w*"
    r"(?:\s+[^\s,]+){0,4}\s*$"
    r"|^(?:ti |vi )?(?:riporto|ecco|here is|below is|this is)\b[^.:;]{0,15}\b(?:the |la |le )?general\w*\s+"
    r"(?:procedur\w*|indicazion\w*|guidance|practices?)(?:\s+[^\s,]+){0,4}\s*$")


def source_note(text: str) -> bool:
    # Nothing after it: "Riporto la procedura generale: isolare..." goes on with a fact.
    return len(text.split()) <= 14 and not re.search(r"[\d:;]", text) and bool(SOURCE_NOTE.search(text.strip()))


_PRIORITY = re.compile(r"\b(?:P|SEV|Sev|sev)[- ]?[0-5]\b")


def absence(text: str) -> bool:
    """A sentence saying what the documentation does not cover ("I numeri di reperibilità per P1 non
    sono presenti nella documentazione"). Read after the source names are blanked."""
    return bool(_ABSENCE.search(text))


def not_a_claim(u: Unit, blank=None) -> bool:
    """A heading naming a topic, with no value of its own (a number, an address, a contact), or a
    sentence saying what the documentation does not cover: nothing the checker could find wrong.
    Values in them are still checked by level 1."""
    if u.block:
        return False
    text = blank(u.plain) if blank else u.plain  # "Customer #2" is a label: its "2" is not a value
    # A value of its own: always checked. A priority ("per un P1") names the topic, not a value.
    if re.search(r"\d|@|https?://", _PRIORITY.sub(" ", text)):
        return False
    return u.heading or bool(_ABSENCE.search(text)) or source_note(text)
