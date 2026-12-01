"""Level-1 checks of what values alone cannot see, without a model. Negations and table roles need
reading: their issues are "soft" (answer_check.settle), shown only when level 2 also rejects the
statement or cannot run; commands are exact.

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

# A condition with "not" is not a negation of the fact: "if the contact does not answer, call the
# deputy" agrees with "no answer within 10 minutes: call the deputy". Removed before comparing.
_CONDITION = re.compile(r"(?i)\b(?:se|if|qualora|nel caso in cui|in case|when|quando)\s+(?:(?:there|it|he|she|they|il contatto|nessuno)\s+)?"
                        r"(?:is |are |does |do |c'è |c’è |ci sono )?(?:not|no|non|nessun[oa]?)\b(?:\s+(?:c'è|c’è|ci sono|risponde|rispondono))?"
                        r"|\bunless\b|\ba meno che(?: non)?\b|\bin (?:assenza|mancanza) di\b|\bsenza (?:risposta|riscontro|conferma)\b"
                        r"|\bwithout (?:an? )?(?:answer|response|reply|acknowledg\w*)\b|\bno (?:answer|response|reply)\b|\bnessuna risposta\b")
_NEG = re.compile(r"(?i)\b(?:not|never|no|cannot|can't|don't|doesn't|mustn't|shouldn't|won't|isn't|aren't|"
                  r"forbidden|prohibited|disallowed|banned|non|mai|nessun[oa]?|vietat[oaie]|divieto|proibit[oaie])\b")
# Words that say the same thing positively ("allowed" for "not forbidden"): left out when the
# statement is compared with its source piece, so they do not hide a flipped meaning.
_POSITIVE = re.compile(r"(?i)\b(?:allowed|permitted|may|can|consentit[oaie]|permess[oaie]|ammess[oaie])\b")
# Pairs of opposite words: the source has one, the statement the other ("confirmed" → "suspected").
_OPPOSITES = [
    # Not "before"/"after": "escalate after 15 minutes if not acknowledged" = "if not acknowledged before".
    ("confirm", "suspect"), ("always", "never"), ("mandat", "option"), ("requir", "option"),
    ("enable", "disabl"), ("minimu", "maximu"), ("increa", "decrea"),
    ("allow", "block"), ("allow", "forbid"), ("consen", "vietat"), ("permes", "vietat"), ("intern", "extern"), ("primar", "backup"), ("primar", "second"),
    ("confer", "sospet"), ("obblig", "facolt"), ("abilit", "disabi"), ("aperto", "chiuso"),
    ("minimo", "massim"), ("sempre", "mai"), ("intern", "estern"),
]
# The source limits a permission ("only when ransomware is confirmed"): a statement without the limit
# says more than the source.
_ONLY = re.compile(r"(?i)\b(?:only|solo|soltanto|unicamente|esclusivamente|solamente)\b")
_CODE_TOKEN = re.compile(r"\S+")


def _norm(line: str) -> str:
    return " ".join(values.normalize(line).split()).strip("`").lower()


def _candidates(passages: list[str]) -> dict[str, str]:
    """Commands as the passages write them: whole lines, a command quoted after ":" in a sentence
    ("Do not run this command on SCADA servers: Stop-Service ..."), and inline code. Each with the
    passage line it comes from."""
    out: dict[str, str] = {}
    for p in passages:
        lines = p.split("\n")
        # A PDF wraps a long command over two lines ("... -IsolationType" / "Full"): the two together count too.
        for x in [*lines, *(f"{a.rstrip()} {b.strip()}" for a, b in zip(lines, lines[1:]) if a.strip() and b.strip())]:
            if not x.strip():
                continue
            out.setdefault(_norm(x), x)
            if ": " in x:
                out.setdefault(_norm(x.rsplit(": ", 1)[1]), x)
            for c in re.findall(r"`([^`\n]+)`", x):
                out.setdefault(_norm(c), x)
    return out


def code(block: str, passages: list[str], before: str = "") -> list[dict]:
    """`before`: the answer's text above the block, for a command the source says not to run."""
    whole = _candidates(passages)
    text = " ".join(_norm(p) for p in passages)
    tokens = set(_CODE_TOKEN.findall(text))
    tokens |= {t.rstrip(".,;:!?)") for t in tokens}  # "…665." at a sentence end is the hash "…665"
    out = []
    for line in block.split("\n"):
        n = _norm(line)
        if not n or n.startswith(("#", "//", "rem ")):
            continue  # a comment
        if n in whole:
            source = whole[n]
            if _NEG.search(source.split(":")[0] if ":" in source else "") and not _NEG.search(before[-300:]):
                out.append({"level": [1], "kind": "value", "text": line.strip(), "value_kind": "command",
                            "reason": f'the source says not to run it: "{source.strip()[:160]}"'})
            continue
        # Cut short: a source command that starts like this line and goes on ("--format raw" dropped).
        longer = next((orig for k, orig in whole.items() if k.startswith(n + " ")), None)
        inside = any(re.search(rf"(?<!\S){re.escape(n)}(?![\w-])", k) for k in whole)
        missing = [t for t in _CODE_TOKEN.findall(n) if t not in tokens and t.strip("\"'") not in tokens
                   and not _host_port(t, tokens)]
        for t in missing[:5]:
            out.append({"level": [1], "kind": "value", "text": _original(line, t), "value_kind": "command"})
        if missing:
            continue
        if longer is None and (inside or len(n.split()) < 2):
            continue  # a value or a command quoted in the passages' prose, as written there
        if longer is not None:
            # A command cut short ("--format raw" dropped): what is left still runs, differently.
            out.append({"level": [1], "kind": "value", "text": line.strip(), "value_kind": "command",
                        "expected": longer.strip()[:200]})
            continue
        # Every word is in the passages, but not in this order: a swapped argument value.
        best = max(whole, key=lambda k: len(set(k.split()) & set(n.split())), default="")
        out.append({"level": [1], "kind": "value", "text": line.strip(), "value_kind": "command",
                    **({"expected": whole[best].strip()[:200]} if best else {})})
    return out


def _host_port(token: str, tokens: set[str]) -> bool:
    """"185.220.101.47:443" where the passage writes "185.220.101.47 on port 443"."""
    m = re.fullmatch(r"([\w.-]+):(\d{1,5})", token)
    return bool(m) and m.group(1) in tokens and (m.group(2) in tokens or any(t.strip(".,;") == m.group(2) for t in tokens))


def _original(line: str, token: str) -> str:
    m = re.search(re.escape(token), line, re.I)
    return line[m.start():m.end()] if m else token


def negation(statement: str, passages: list[str]) -> list[dict]:
    """The statement, or one of its clauses, and the passage piece most like it disagree: on "not"
    ("allowed" where the source says "forbidden"), on a pair of opposite words ("suspected" where it
    says "confirmed"), or the source limits it with "only" and the statement does not."""
    for clause in [statement, *values.segments(statement)]:
        found = _negation(clause, passages)
        if found:
            return [{"level": [1], "kind": "statement", "text": statement, "reason": found}]
    return []


def _neutral(text: str) -> str:
    return _POSITIVE.sub(" ", _NEG.sub(" ", text))


def _closest(statement: str, passages: list[str]) -> tuple[float, str, set[str]]:
    own = {w for w in values._stems(_neutral(statement)) if not _opposite_word(w)}
    if len(own) < 3:
        return 0.0, "", own
    best, piece = 0.0, ""
    for p in passages:
        for s in values.segments(p):
            stems = values._stems(_neutral(s))
            sim = len(own & stems) / len(own)
            if sim > best:
                best, piece = sim, s
    return best, piece, own


def _opposite_word(stem: str) -> bool:
    return any(stem.startswith(a) or stem.startswith(b) for a, b in _OPPOSITES)


def _has(stems: set[str], prefix: str) -> bool:
    return any(w.startswith(prefix) for w in stems)


def _negation(statement: str, passages: list[str]) -> str | None:
    best, piece, _ = _closest(statement, passages)
    if best < 0.7:
        return None
    quote = f'"{piece.strip()[:160]}"'
    s_neg, p_neg = _CONDITION.sub(" ", statement), _CONDITION.sub(" ", piece)
    if bool(_NEG.search(s_neg)) != bool(_NEG.search(p_neg)) and _negated_shared(s_neg, p_neg):
        # "Do not reboot" and "rebooting is forbidden" agree: both say no.
        return f"the source says the opposite: {quote}"
    said, source = values._stems(statement), values._stems(piece)
    for a, b in _OPPOSITES:
        for x, y in ((a, b), (b, a)):
            if _has(source, x) and not _has(source, y) and _has(said, y) and not _has(said, x):
                return f"the source says the opposite: {quote}"
    if _ONLY.search(piece) and not _ONLY.search(statement) and not _NEG.search(statement):
        return f"the source allows it only in a narrower case: {quote}"
    return None


def _negated_shared(statement: str, piece: str) -> bool:
    """The "not" is about something both sides talk about: the words right after it on the negated
    side are on the other side too. A row "... high impact but not yet confirmed. | ..." is not the
    opposite of the clause "strongly suspected activity on relevant assets", which says nothing
    about confirmation."""
    negated, other = (statement, piece) if _NEG.search(statement) else (piece, statement)
    theirs = values._stems(other)
    for m in _NEG.finditer(negated):
        tail = re.split(r"[.;|\n]", negated[m.end():m.end() + 60], maxsplit=1)[0]  # up to the end of its clause
        after = [w for word in re.findall(r"\w+", tail) for w in values._stems(word) if len(w) > 3][:3]
        if not after or any(w in theirs for w in after):
            return True
    return False


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _tables(passages: list[str]) -> list[tuple[list[str], list[list[str]]]]:
    """Tables of the passages: (headers, rows). An empty cell takes the value above it, as a merged
    cell reads ("| | Paolo Gatti |" under "| Primary | Elena Russo |" is Primary too)."""
    out = []
    for p in passages:
        block: list[str] = []
        for r in [*p.split("\n"), ""]:
            if re.match(r"^\s*\|.*\|\s*$", r):
                if not re.match(r"^\s*\|[\s\-:|]+\|\s*$", r):
                    block.append(r)
                continue
            if len(block) >= 2:
                headers, rows = [h.lower() for h in _cells(block[0])], [_cells(x) for x in block[1:]]
                for i in range(1, len(rows)):
                    for j, c in enumerate(rows[i]):
                        if not c and j < len(rows[i - 1]):
                            rows[i][j] = rows[i - 1][j]
                out.append((headers, rows))
            block = []
    return out


def _key(cell: str) -> str:
    """A cell as compared: its values when it has some ("+39 06 5550 1201" = "06 5550 1201"), else its words."""
    vals = values.extract(cell)
    if vals:
        return "|".join(sorted(f"{v.kind}:{v.key}" for v in vals))
    return " ".join(values.normalize(cell).lower().split())


def _eq(a: str, b: str) -> bool:
    if " ".join(a.lower().split()) == " ".join(b.lower().split()):
        return True
    va, vb = values.extract(a), values.extract(b)
    return bool(va) and bool(vb) and all(any(values._same(x, y) for y in vb) for x in va)


def row(statement: str, passages: list[str]) -> list[dict]:
    """`statement`: a row as the check sends it ("Role: Primary | Name: Sara Conti | Phone: ...").

    The source row it is about is the one sharing the most cells (at least two, and only one such
    row); each cell must be that row's cell of the same column. A cell holding another row's value
    there (a name, a phone, a status of the next row) is an issue. Columns are matched by name, or by
    where the values are when the answer renames them ("Function | Person | Number")."""
    cells = []
    for cell in statement.split(" | "):
        h, v = cell.split(": ", 1) if ": " in cell else ("", cell)
        cells.append((h.strip().lower(), v.strip()))
    out = []
    for headers, rows in _tables(passages):
        cols = []
        for h, v in cells:
            if h and h in headers:
                cols.append(headers.index(h))
                continue
            where = [j for j in range(len(headers)) if v and any(j < len(r) and _eq(r[j], v) for r in rows)]
            cols.append(where[0] if len(where) == 1 else None)
        if sum(c is not None for c in cols) < 2:
            continue

        def score(r):
            return sum(1 for (h, v), c in zip(cells, cols) if v and c is not None and c < len(r) and _eq(r[c], v))
        ranked = sorted(rows, key=score, reverse=True)
        best = None
        if ranked and score(ranked[0]) >= 2 and (len(ranked) == 1 or score(ranked[1]) < score(ranked[0])):
            best = ranked[0]
        elif cols and cols[0] == 0 and cells[0][1]:
            # The row's own key (week 49, the ticket number) names it when the other cells do not.
            keyed = [r for r in rows if r and _eq(r[0], cells[0][1])]
            best = keyed[0] if len(keyed) == 1 else None
        if best is None:
            continue
        for (h, v), c in zip(cells, cols):
            if not v or c is None or c >= len(best) or _eq(best[c], v):
                continue
            # Another row's value in this column, or this row's value of another column (a swap).
            if any(c < len(r) and _eq(r[c], v) for r in rows if r is not best) or any(_eq(x, v) for x in best):
                out.append({"level": [1], "kind": "value", "text": v, "value_kind": "role", "expected": best[c]})
        if out:
            return out
    return out


def prose_rows(statement: str, passages: list[str]) -> list[dict]:
    """A sentence naming a table row by its first cell ("the primary contact", "ticket INC0045188")
    with a value of another row in another column ("Sara Conti", the backup; "In progress", the
    status of the other ticket). Rows sharing a merged first cell ("Primary" over two rows) are named together."""
    def norm(x: str) -> str:
        return " ".join(values.normalize(x).lower().split())

    def said(x: str, text: str) -> bool:
        return bool(re.search(rf"(?<![\w-]){re.escape(norm(x))}(?![\w-])", text))

    out = []
    for piece in values.segments(statement):
        low = norm(piece)
        for headers, rows in _tables(passages):
            firsts = {norm(r[0]) for r in rows if r and len(r[0]) >= 2 and said(r[0], low)}
            if len(firsts) != 1:
                continue  # no row named, or rows of different keys: nothing to tell
            named = [r for r in rows if r and norm(r[0]) in firsts]
            for r in rows:
                if r in named:
                    continue
                for j in range(1, len(r)):
                    cell = r[j]
                    mine = [n[j] for n in named if j < len(n)]
                    if len(cell) < 3 or not mine or any(_eq(cell, m) for m in mine):
                        continue
                    if sum(1 for x in rows if j < len(x) and _eq(x[j], cell)) > 1:
                        continue  # a value many rows share ("24/7")
                    if said(cell, low) and not any(said(m, low) for m in mine):
                        out.append({"level": [1], "kind": "value", "text": cell, "value_kind": "role",
                                    "expected": " / ".join(dict.fromkeys(mine))})
    return out
