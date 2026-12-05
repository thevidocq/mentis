"""Answer check: is every statement of an answer in its sources?

The statements come with their sources (an answer in blocks, units.from_blocks), or are read from
the Markdown (units.split) when the model ignored the block format.

Level 1 (values.py, structure.py) always runs, at once and without a model, and checks what rules
check exactly: values (contacts, codes, commands, times) must be in the passages a statement cites,
and every statement needs a source. What needs reading (an equivalent quantity, a value that may
belong to another fact or row, a flipped meaning, the wrong source) is a "soft" issue: kept only when
level 2 also rejects the statement, or when level 2 cannot run. Level 2 (judge.py) asks a model,
chosen by llm_config.checker_for, and judges the meaning. Per customer (tenant settings "answer_check"):
- "warn" (default): the answer is shown at once; level 2 runs after it and its result is added;
- "hide": both levels run before the answer is shown; an answer that fails is written again once,
  then replaced by "Not found" (the hidden text is kept for audit, never sent to the browser);
- "off": level 2 does not run (level 1 still does).

The result is stored on the message (ChatMessage.check):
  {"level2": "pending" | "ok" | "unavailable" | "off", "issues": [...], "checker": {"name", "model"},
   "hidden": bool, "hidden_answer": str (audit only), "blocks": [...] (the answer in blocks, for replay.py)}
Issues: {"level": [1] | [2] | [1, 2], "kind": "value" | "statement" | "uncited" | "no_citations" | "language", "text",
         "statement"?, "expected"?, "reason"?, "soft"?}
"level2" is "ok" only when the checker read at least one statement ("unavailable" otherwise).
"""

import logging
import re

from app.services.answer_check import judge as judge_mod
from app.services.answer_check import structure, values
from app.services.answer_check import units as units_mod

_log = logging.getLogger("mentis.answer_check")

MODES = ("warn", "hide", "off")
DEFAULT_MODE = "warn"
PENDING_TIMEOUT_S = 200  # longer than the check itself (judge.TOTAL_SECONDS)


def mode_of(settings: dict | None) -> str:
    m = (settings or {}).get("answer_check")
    return m if m in MODES else DEFAULT_MODE


def _in(statement: str, issues: list[dict], cites: list[int] | None = None) -> list[dict]:
    """Issues carry their statement, so the chat marks the value in that statement (the same value
    may appear elsewhere in the answer, correct) and level 2 joins its verdict to the right one; and
    the passages it cites (also inherited from its parent), so the flag can open them."""
    return [{**i, "statement": statement, **({"cites": list(cites)} if cites else {})} for i in issues]


# The sentence the answer rules ask for in a partial answer ("The documentation does not cover medium
# incidents."): it states what is missing, not a fact, so it needs no citation (level 2 still reads it).
_NOT_COVERED = re.compile(
    r"\b(?:documentation|documents?|passages?|sources?|runbooks?|documentazione|documenti|fonti|passaggi)\b.{0,40}?"
    r"\b(?:does|do|did|is|are)?\s*(?:not|n't|no longer)\s+(?:cover|covered|say|state|mention|specify|contain|include|describe|give|list|provide)"
    r"|\b(?:non|nessun[ao]?)\b.{0,30}?\b(?:copr\w*|indic\w*|riport\w*|dic\w*|specific\w*|contien\w*|menzion\w*|descriv\w*|cit\w*)"
    r"|\bnot (?:covered|stated|specified|mentioned|documented) (?:in|by) the\b", re.I)


def _all_words_cited(text: str, cited: list[str]) -> bool:
    """A short uncited sentence whose every word is in a passage the answer cites ("Call Mario Rossi."
    before "His phone is ... [1]"): level 2 judges it; an order no passage has ("Reboot the host.") is an issue."""
    own = values._stems(text)
    return bool(own) and any(own <= values._stems(p) for p in cited)


def _loose(text: str) -> set[str]:
    return {w.rstrip("s")[:5] for w in values._stems(text)}


def _mostly_in(text: str, passages: list[str]) -> bool:
    """At least half of the words of `text` (loosely: "hosts" = "host") are in the passages."""
    own = _loose(text)
    if len(own) < 3:
        return True
    have = set().union(*(_loose(p) for p in passages)) if passages else set()
    return len(own & have) / len(own) >= 0.5


def _right_source(statement: str, nums: list[int], passages: dict[int, str], cited: set[int]) -> int | None:
    """Another passage this answer cites that has the statement: its values, its words, and no
    flipped meaning. The statement was right but given (or inherited from its heading) the wrong number."""
    for n in sorted(cited - set(nums)):
        if n not in passages:
            continue
        one = {n: passages[n]}
        if values.extract(statement) and values.check(statement, one, [passages[n]]):
            continue
        if not values.extract(statement) and not _well_in(statement, passages[n]):
            continue
        if _mostly_in(statement, [passages[n]]) and not structure.negation(statement, [passages[n]]):
            return n
    return None


def _well_in(text: str, passage: str) -> bool:
    """Most words of a statement without values are in the passage (stricter than _mostly_in)."""
    own = _loose(text)
    return len(own) >= 3 and len(own & _loose(passage)) / len(own) >= 0.75


def _customer_also(statement: str, nums: list[int], passages: dict[int, str], general: set[int]) -> str | None:
    """A statement taken from the General Knowledge Base alone while a passage of the customer's own
    documentation is about the same thing: on conflicts the customer's procedure wins, so the User
    must look at it ("reset the password" from the playbook, "do not reset passwords" for this customer)."""
    if not general or not nums or not set(nums) <= general:
        return None
    own = values._stems(statement)
    if len(own) < 3:
        return None
    for n, text in passages.items():
        if n in general:
            continue
        for piece in values.segments(text):
            shared = own & values._stems(piece)
            if len(shared) >= 3 and len(shared) / len(own) >= 0.5:
                return (f"taken from the General Knowledge Base, but the customer's own documentation [{n}] also covers this: "
                        f"check it, the customer's procedure wins (\"{piece.strip()[:120]}\")")
    return None


GENERAL_ALIASES = ("General Knowledge Base", "Knowledge Base generale", "base di conoscenza generale", "Knowledge Base")


def names_blank(citations: list[dict], extra: list[str] | None = None):
    """A function blanking the source labels of this answer in a statement: the customers' names, the
    General Knowledge Base and (in `extra`) the names of the documents cited. "La documentazione di Acme Bank indica..." names where a fact comes
    from: the name is in the passage's label, not in its text, and must not be checked as a value."""
    names = {str(c.get("tenant") or "").strip() for c in citations if isinstance(c, dict)} - {""}
    names |= {str(n).strip() for n in (extra or []) if str(n).strip()}  # the chat's customers, cited or not
    names |= set(GENERAL_ALIASES)
    # A document's name is also written without its extension ("ScalpGuard Rapporto").
    names |= {stem for n in names if re.search(r"\.\w{2,5}$", n) and len(stem := n.rsplit(".", 1)[0].strip()) > 3}
    if not names:
        return lambda text: text
    alts = [re.escape(n) for n in sorted(names, key=len, reverse=True)]
    # "Customer #2" written translated ("Cliente #2"): the number after "#" identifies it.
    alts += [r"\w+\s+" + re.escape(m.group(1)) for n in names if (m := re.fullmatch(r"\S+\s+(#\d+)", n))]
    rx = re.compile(r"(?i)(?<![\w#])(?:" + "|".join(alts) + r")(?![\w])")
    return lambda text: re.sub(r"\s+", " ", rx.sub(" ", text)).strip()


def labelled(passages: dict[int, str], citations: list[dict]) -> dict[int, str]:
    """Passages headed by their source ("Source: Acme Bank"), for the level-2 checker: so it knows
    that "the customer's documentation says" is right for a customer passage."""
    label = {int(c["n"]): str(c.get("tenant") or "") for c in citations if isinstance(c, dict) and c.get("n") is not None}
    return {n: (f"Source: {label[n]}\n{t}" if label.get(n) else t) for n, t in passages.items()}


# Values level 1 cannot settle alone: a quantity written another way ("un quarto d'ora"), a number.
_QUANTITY = {"duration", "wduration", "range", "hm", "bdays", "number"}


def _soft(issue: dict) -> bool:
    """Needs reading, not matching: a quantity not found as written, a value that may belong to
    another fact or row, a flipped meaning ("not", "only", opposite words), a right statement under
    the wrong source, an item whose words are not in its parent's passage."""
    if issue.get("kind") == "value":
        return issue.get("value_kind") in _QUANTITY or issue.get("value_kind") == "role" or bool(issue.get("elsewhere"))
    return issue.get("kind") == "statement" and not issue.get("customer")


def level1(content: str, citations: list[dict], passages: dict[int, str], general: set[int] | None = None,
           names: list[str] | None = None, units: list | None = None) -> list[dict]:
    """Values and citations, no model. `units`: the statements of an answer in blocks (else read
    from `content`).

    - Each statement's values (prose, code blocks, table rows) must be in the passages **that
      statement** cites (a value found only in another passage, e.g. an attacker's ticket or another
      customer's document, does not count). An uncited heading over cited items: its values must be in
      the passages its items cite.
    - Code blocks line by line (an invented flag or argument), table cells under their column (a
      role swap), and a statement saying the opposite of the passage piece it repeats (negation):
      see structure.py.
    - Issues that need reading are marked "soft" (see `settle`).
    - A statement with a value, or of at least three words (six for a label line with ":"), and no
      citation is an issue ("uncited"), except the sentence saying what the documentation does not cover.
      Every uncited statement also goes to level 2, which accepts it only if it states no fact of its
      own (so "Wipe DC01." cannot pass for being short).
    - An answer with no citation at all is one issue ("no_citations").
    """
    if not citations:
        cited = {}
        issues = values.check(content, cited, list(passages.values()))
        issues.append({"level": [1], "kind": "no_citations", "text": ""})
        return issues
    issues: list[dict] = []
    blank = names_blank(citations, names)
    all_cited = {int(c["n"]): passages[int(c["n"])] for c in citations
                 if isinstance(c, dict) and c.get("n") is not None and int(c["n"]) in passages}
    cited_texts = [passages[int(c["n"])] for c in citations if isinstance(c, dict) and int(c.get("n", 0)) in passages]
    for u in units if units is not None else units_mod.split(content):
        statement = u.text or u.raw
        nums = u.cites or u.scope
        before = len(issues)
        try:
            plain = blank(u.plain)  # customer names and "General Knowledge Base" are labels, not values
            if nums:
                own = {n: passages[n] for n in nums if n in passages}
                texts = list(own.values())
                found = values.check(plain, own, texts)
                if found and not u.cites and u.scope:
                    # An uncited heading or lead line ("Contatto CISO per P1 nel weekend" over the contacts
                    # table) names its topic with words of the answer: a value in any passage the answer
                    # cites is not invented. A value in none of them still is.
                    anywhere = {i.get("text") for i in values.check(plain, all_cited, cited_texts)}
                    found = [i for i in found if i.get("text") in anywhere]
                if _NOT_COVERED.search(plain) or units_mod.absence(plain):
                    # "The documentation does not cover closing a P1 ...": the priority names the topic.
                    found = [i for i in found if i.get("value_kind") != "priority"]
                issues += _in(statement, found, nums)
                if u.block == "code":
                    at = content.find(u.raw)
                    issues += _in(statement, structure.code(u.raw, texts, units_mod.plain(content[:at]) if at > 0 else ""), nums)
                elif u.block == "row" and not u.intro:
                    issues += _in(statement, structure.row(u.plain, texts), nums)
                elif not u.intro:
                    issues += _in(statement, structure.negation(plain, texts), nums)
                    issues += _in(statement, structure.prose_rows(plain, texts), nums)
                    conflict = _customer_also(plain, nums, passages, general or set())
                    if conflict:
                        issues += _in(statement, [{"level": [1], "kind": "statement", "text": statement, "reason": conflict,
                                                   "customer": True}], nums)
                    if u.inherited and not _mostly_in(plain, texts):
                        # An item that borrows its parent's citation but whose words are not there ("Wipe the
                        # SCADA historian." under "When ransomware is confirmed [1]:"): an order of its own.
                        issues.append({"level": [1], "kind": "uncited", "text": u.raw, "statement": statement, "soft": True})
                if len(issues) > before and not u.block and not u.intro:
                    moved = _right_source(plain, nums, passages, {int(c["n"]) for c in citations if isinstance(c, dict)})
                    if moved is not None:
                        # Right, but under another source of this answer: say which, not "not supported".
                        issues[before:] = _in(statement, [{"level": [1], "kind": "statement", "text": u.raw, "wrong_source": True,
                                                           "reason": f"the cited source does not say this; passage {moved} of this answer does"}], [moved])
                if "[link removed]" in u.plain:
                    # The model wrote an address no passage gives: removed, and said so.
                    issues.append({"level": [1], "kind": "value", "text": "[link removed]", "value_kind": "url",
                                   "statement": statement})
            elif units_mod.source_note(plain):
                continue
            elif _NOT_COVERED.search(plain) or u.missing or units_mod.absence(plain):
                # What the documentation does not cover ("Why port 443 is used for the VPN is not documented"):
                # no citation needed, but a contact, address, code or time in it must be in the answer's sources
                # (a priority or a bare number names the topic: "Cliente #2", "the 3 steps"). A value they lack
                # is a value issue: one the question gives is settled by level 2, which reads the question
                # (runner.question_values); an invented one stays.
                issues += _in(statement, [i for i in values.check(plain, all_cited, cited_texts)
                                          if i.get("value_kind") not in ("priority", "number")])
            elif u.heading and len(plain.split()) <= 8 and not values.check(plain, all_cited, cited_texts):
                continue  # a short heading ("P4 – Bassa") whose values are in the answer's sources: a topic  # what the documentation does not cover ("...does not cover P3 incidents"): level 2 reads it
            elif values.extract(plain) or (not u.intro and u.block != "row"
                                             and (len(plain.split()) >= 6 or (len(plain.split()) >= 3 and ":" not in plain
                                                                                and not _all_words_cited(plain, cited_texts)))):
                issues.append({"level": [1], "kind": "uncited", "text": u.raw, "statement": statement})
        finally:
            for i in issues[before:]:
                if u.at and "at" not in i:
                    i["at"] = u.at  # where the statement is (0.10.0): the chat marks it there
    out, seen = [], set()
    for i in issues:
        key = (i["kind"], i["text"], i.get("statement"))
        if key not in seen:
            seen.add(key)
            out.append({**i, "soft": True} if _soft(i) else i)
    return out


def language(content: str, expected: str | None, units: list | None = None) -> list[dict]:
    """The answer in another language than the question's (services/language): one issue, level 1.
    Only the answer's own prose is read (not code blocks or table rows, often copied from English
    documents), and only a clear identification counts."""
    from app.services import language as lang

    if not expected:
        return []
    units = units if units is not None else units_mod.split(content)
    prose = "\n".join(u.plain for u in units if u.block not in ("code", "row"))
    found = lang.of_answer(prose)
    if found is None or found == expected:
        return []
    return [{"level": [1], "kind": "language", "text": "", "expected": lang.name(expected), "found": lang.name(found)}]


def level2(cfg: dict, content: str, passages: dict[int, str], names: list[str] | None = None,
           units: list | None = None, context: list[dict] | None = None,
           question: str | None = None) -> tuple[list[dict], judge_mod.Verdict]:
    """Statements the checker rejects, as issues (raises llm.LLMError when it cannot check). The
    verdict also lists the statements it read (`verdict.statements`), for `settle`. `context`: the
    lines of the customer's documentation that write a name the cited passages lack
    (runner.documented_names)."""
    units = units if units is not None else units_mod.split(content)
    verdict = judge_mod.judge(cfg, units, passages, blank=names_blank([], names), context=context, question=question)
    verdict.statements = {units[i].text or units[i].raw for i in verdict.judged}
    moved: dict[int, list[int]] = {}
    if verdict.unsupported:
        # Right, under the wrong number (0.10.1)? Read against the answer's other passages; a checker
        # that fails here leaves the statements "not supported", as level 2 found them.
        try:
            moved, tin, tout = judge_mod.relocate(cfg, units, [v["unit"] for v in verdict.unsupported], passages,
                                                  context=context, question=question)
            verdict.input_tokens += tin
            verdict.output_tokens += tout
        except Exception:  # noqa: BLE001 - the first verdict stands
            _log.warning("answer check: relocating rejected statements failed", exc_info=True)
    return [_level2_issue(units[v["unit"]], v["reason"], moved.get(v["unit"])) for v in verdict.unsupported], verdict


def settle(l1: list[dict], l2: list[dict], verdict) -> list[dict]:
    """Level 1's soft issues once level 2 has read the answer: one on a statement level 2 read and
    accepted is dropped ("quindici minuti" for "15 min" is the same time); one level 2 rejected, or
    did not read, stays. Without a verdict (level 2 off or not available) every issue stays."""
    read = getattr(verdict, "statements", None)
    if not read:
        return l1
    rejected = {s.get("statement") or s["text"] for s in l2}
    return [i for i in l1 if not i.get("soft") or (i.get("statement") or i["text"]) in rejected
            or (i.get("statement") or i["text"]) not in read]


def _level2_issue(u, reason, moved: list[int] | None = None) -> dict:
    at = {"at": u.at} if u.at else {}
    if moved:
        # Its facts are in another passage the answer was written from: a wrong or missing citation,
        # not an invented fact. `moved`: the runner gives the statement those sources (runner.recite)
        # and drops the issue; where it cannot (an answer without blocks), it shows as a wrong source.
        where = ", ".join(map(str, moved))
        at = {**at, "wrong_source": True, "moved": True, "cites": moved, "was": list(u.cites)}
        reason = f"the cited source does not say this; passage {where} of this answer does"
    if u.block == "row":
        # Without a place (an answer in Markdown), a row is marked on its first cell, inside the row the
        # User sees ("Role: ..." is not in the text); with one, the whole row (0.10.0).
        first = next((c.strip() for c in u.text.strip().strip("|").split("|") if c.strip()), u.text)
        return {"level": [2], "kind": "statement", "text": units_mod.plain(first), "statement": u.text, "reason": reason, **at}
    return {"level": [2], "kind": "statement", "text": u.raw, "statement": u.text or u.raw, "reason": reason, **at}


def merge(l1: list[dict], l2: list[dict]) -> list[dict]:
    """A statement rejected by level 2 that level 1 already flagged (a wrong value, no citation) is
    one problem found by both: those issues become level [1, 2] and the statement is not repeated.
    Only issues of the same statement are joined."""
    out = [dict(i) for i in l1]
    l2 = list({(s["kind"], s.get("statement") or s["text"]): s for s in l2}.values())  # named twice
    for s in l2:
        key = s.get("statement") or s["text"]
        same = [i for i in out if i["kind"] in ("value", "uncited", "statement") and i.get("level") != [2]
                and (i.get("statement") or i["text"]) == key]
        if same:
            for i in same:
                i["level"] = [1, 2]
        else:
            out.append(s)
    return out


def public(check: dict | None, created_at=None, content: str | None = None) -> dict | None:
    """What the browser gets: never the hidden answer; a check left pending too long is unavailable;
    soft issues only once level 2 has decided on them (while it reads, they are not shown)."""
    if not check:
        return None
    out = {k: v for k, v in check.items() if k not in ("hidden_answer", "blocks")}
    if content is not None and out.get("issues") and not check.get("hidden"):
        from app.services.answer_check import placement

        out["issues"] = placement.place(out["issues"], check.get("blocks"), content)  # where each is (0.10.0)
    if out.get("level2") == "pending" and created_at is not None:
        from app.models.base import utcnow

        created = created_at if created_at.tzinfo else created_at.replace(tzinfo=utcnow().tzinfo)
        if (utcnow() - created).total_seconds() > PENDING_TIMEOUT_S:
            out["level2"] = "unavailable"
    if out.get("level2") == "pending" and out.get("issues"):
        out["issues"] = [i for i in out["issues"] if not i.get("soft")]
    return out


def history_note(check: dict | None) -> str:
    """Added to a flagged answer when it goes back to the LLM as history, so the error does not spread."""
    # The language of an answer says nothing about its facts.
    issues = [i for i in (check or {}).get("issues") or [] if i.get("kind") != "language"]
    if (check or {}).get("hidden"):  # a hidden answer is already replaced by a plain note
        return ""
    if not issues:
        if (check or {}).get("level2") in ("pending", "unavailable"):
            # Not (yet) checked: the model must not take it as verified when it answers the follow-up.
            return ("\n\n[Automatic check: this answer has not been checked against the sources. "
                    "Do not rely on it; answer only from the passages." + _INTERNAL + "]")
        return ""
    parts = [i["text"] for i in issues if i.get("text")][:5]  # values, unsupported and uncited statements
    what = "; ".join(f'"{p[:120]}"' for p in parts) or "statements without a source"
    return (f"\n\n[Automatic check: this answer contained content not found in the sources ({what}). "
            "Do not rely on it; answer only from the passages." + _INTERNAL + "]")


# The User never sees these notes: an answer that says "what I told you before is not confirmed"
# about an answer that was right only confuses (a follow-up sent before level 2 had finished).
_INTERNAL = " This note is for you only: never mention it, and do not comment on earlier answers."
