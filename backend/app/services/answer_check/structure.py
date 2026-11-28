"""Level-1 checks of what values alone cannot see, without a model:

- commands: every line of a code block must be in the cited passages as written; otherwise the
  words of it the passages do not have are issues ("-Force", "Full" where the runbook says
  "Selective"): an invented flag or argument changes what the analyst runs;
- negation: a statement saying the opposite of the passage piece it repeats ("closes a P1 incident
  without approval" where the source says "never closes"; "isolate the domain controllers" where it
  says "do not isolate");
- table roles: a row whose cells sit under other columns in the source table ("Primary: Giulia" where
  the source has Giulia as Backup).
"""

import re

from app.services.answer_check import values

_NEG = re.compile(r"(?i)\b(?:not|never|no|cannot|can't|don't|doesn't|mustn't|shouldn't|won't|isn't|aren't|"
                  r"non|mai|nessun[oa]?|vietato|divieto)\b")
_CODE_TOKEN = re.compile(r"\S+")


def _norm(line: str) -> str:
    return " ".join(values.normalize(line).split()).strip("`").lower()


def code(block: str, passages: list[str]) -> list[dict]:
    lines = {_norm(x) for p in passages for x in p.split("\n") if x.strip()}
    text = " ".join(_norm(p) for p in passages)
    tokens = set(_CODE_TOKEN.findall(text))
    out = []
    for line in block.split("\n"):
        n = _norm(line)
        if not n or n.startswith(("#", "//", "rem ")) or n in lines or any(n in x for x in lines):
            continue  # a comment, or the line as the runbook writes it
        missing = [t for t in _CODE_TOKEN.findall(n) if t not in tokens and t.strip("\"'") not in tokens
                   and not _host_port(t, tokens)]
        for t in missing[:3]:
            out.append({"level": [1], "kind": "value", "text": _original(line, t), "value_kind": "command"})
    return out


def _host_port(token: str, tokens: set[str]) -> bool:
    """"185.220.101.47:443" where the passage writes "185.220.101.47 on port 443"."""
    m = re.fullmatch(r"([\w.-]+):(\d{1,5})", token)
    return bool(m) and m.group(1) in tokens and (m.group(2) in tokens or any(t.strip(".,;") == m.group(2) for t in tokens))


def _original(line: str, token: str) -> str:
    m = re.search(re.escape(token), line, re.I)
    return line[m.start():m.end()] if m else token


def negation(statement: str, passages: list[str]) -> list[dict]:
    """The statement, or one of its clauses, and the passage piece most like it disagree on "not"."""
    for clause in [statement, *values.segments(statement)]:
        found = _negation(clause, passages)
        if found:
            return [{"level": [1], "kind": "statement", "text": statement, "reason": found}]
    return []


def _negation(statement: str, passages: list[str]) -> str | None:
    own = values._stems(_NEG.sub(" ", statement))
    if len(own) < 3:
        return None
    best, piece = 0.0, ""
    for p in passages:
        for s in values.segments(p):
            stems = values._stems(_NEG.sub(" ", s))
            sim = len(own & stems) / len(own)
            if sim > best:
                best, piece = sim, s
    if best < 0.7 or bool(_NEG.search(statement)) == bool(_NEG.search(piece)):
        return None
    return f'the source says the opposite: "{piece.strip()[:160]}"'


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _tables(passages: list[str]) -> list[tuple[list[str], list[list[str]]]]:
    out = []
    for p in passages:
        rows = [r for r in p.split("\n") if re.match(r"^\s*\|.*\|\s*$", r)]
        rows = [r for r in rows if not re.match(r"^\s*\|[\s\-:|]+\|\s*$", r)]
        if len(rows) >= 2:
            out.append(([h.lower() for h in _cells(rows[0])], [_cells(r) for r in rows[1:]]))
    return out


def row(statement: str, passages: list[str]) -> list[dict]:
    """`statement`: a row as the check sends it ("Week: 49 | Primary: Giulia Neri | Backup: Marco Verdi")."""
    pairs = []
    for cell in statement.split(" | "):
        if ": " not in cell:
            return []
        h, v = cell.split(": ", 1)
        pairs.append((h.strip().lower(), v.strip()))
    out = []
    for headers, rows in _tables(passages):
        if not {h for h, _ in pairs} <= set(headers):
            continue
        cols = {h: headers.index(h) for h, _ in pairs}
        # The source row this one is about: the one sharing the most cells.
        # The first column names the row (a week, a role): it counts double.
        def score(r):
            return sum((2 if k == 0 else 1) for k, (h, v) in enumerate(pairs) if cols[h] < len(r) and r[cols[h]].lower() == v.lower())
        best = max(rows, key=score, default=None)
        if best is None:
            continue
        for h, v in pairs:
            got = best[cols[h]] if cols[h] < len(best) else ""
            if got.lower() != v.lower() and any(c.lower() == v.lower() for c in best):
                out.append({"level": [1], "kind": "value", "text": v, "value_kind": "role", "expected": got})
        return out
    return out
