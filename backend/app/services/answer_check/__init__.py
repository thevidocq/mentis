"""Answer check: is every statement of an answer in its sources?

Level 1 (values.py) always runs, at once and without a model. Level 2 (judge.py) asks a model,
chosen by llm_config.checker_for. Per customer (tenant settings "answer_check"):
- "warn" (default): the answer is shown at once; level 2 runs after it and its result is added;
- "hide": both levels run before the answer is shown; an answer that fails is written again once,
  then replaced by "Not found" (the hidden text is kept for audit, never sent to the browser);
- "off": level 2 does not run (level 1 still does).

The result is stored on the message (ChatMessage.check):
  {"level2": "pending" | "ok" | "unavailable" | "off", "issues": [...], "checker": {"name", "model"},
   "hidden": bool, "hidden_answer": str (audit only)}
Issues: {"level": [1] | [2] | [1, 2], "kind": "value" | "statement" | "uncited" | "no_citations", "text",
         "statement"?, "expected"?, "reason"?}
"level2" is "ok" only when the checker read at least one statement ("unavailable" otherwise).
"""

import re

from app.services.answer_check import judge as judge_mod
from app.services.answer_check import structure
from app.services.answer_check import units as units_mod
from app.services.answer_check import values

MODES = ("warn", "hide", "off")
DEFAULT_MODE = "warn"
PENDING_TIMEOUT_S = 200  # longer than the check itself (judge.TOTAL_SECONDS)


def mode_of(settings: dict | None) -> str:
    m = (settings or {}).get("answer_check")
    return m if m in MODES else DEFAULT_MODE


def _in(statement: str, issues: list[dict]) -> list[dict]:
    """Issues carry their statement, so the chat marks the value in that statement (the same value
    may appear elsewhere in the answer, correct) and level 2 joins its verdict to the right one."""
    return [{**i, "statement": statement} for i in issues]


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


def level1(content: str, citations: list[dict], passages: dict[int, str]) -> list[dict]:
    """Values and citations, no model.

    - Each statement's values (prose, code blocks, table rows) must be in the passages **that
      statement** cites (a value found only in another passage, e.g. an attacker's ticket or another
      customer's document, does not count). An uncited heading over cited items: its values must be in
      the passages its items cite.
    - Code blocks line by line (an invented flag or argument), table cells under their column (a
      role swap), and a statement saying the opposite of the passage piece it repeats (negation):
      see structure.py.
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
    cited_texts = [passages[int(c["n"])] for c in citations if isinstance(c, dict) and int(c.get("n", 0)) in passages]
    for u in units_mod.split(content):
        statement = u.text or u.raw
        nums = u.cites or u.scope
        if nums:
            own = {n: passages[n] for n in nums if n in passages}
            texts = list(own.values())
            issues += _in(statement, values.check(u.plain, own, texts))
            if u.block == "code":
                issues += _in(statement, structure.code(u.raw, texts))
            elif u.block == "row" and not u.intro:
                issues += _in(statement, structure.row(u.plain, texts))
            elif not u.intro:
                issues += _in(statement, structure.negation(u.plain, texts))
        elif _NOT_COVERED.search(u.plain):
            continue  # what the documentation does not cover ("...does not cover P3 incidents"): level 2 reads it
        elif values.extract(u.plain) or (not u.intro and u.block != "row"
                                         and (len(u.plain.split()) >= 6 or (len(u.plain.split()) >= 3 and ":" not in u.plain
                                                                            and not _all_words_cited(u.plain, cited_texts)))):
            issues.append({"level": [1], "kind": "uncited", "text": u.raw, "statement": statement})
    out, seen = [], set()
    for i in issues:
        key = (i["kind"], i["text"], i.get("statement"))
        if key not in seen:
            seen.add(key)
            out.append(i)
    return out


def level2(cfg: dict, content: str, passages: dict[int, str]) -> tuple[list[dict], judge_mod.Verdict]:
    """Statements the checker rejects, as issues (raises llm.LLMError when it cannot check)."""
    units = units_mod.split(content)
    verdict = judge_mod.judge(cfg, units, passages)
    return [{"level": [2], "kind": "statement", "text": units[v["unit"]].raw,
             "statement": units[v["unit"]].text or units[v["unit"]].raw, "reason": v["reason"]}
            for v in verdict.unsupported], verdict


def merge(l1: list[dict], l2: list[dict]) -> list[dict]:
    """A statement rejected by level 2 that level 1 already flagged (a wrong value, no citation) is
    one problem found by both: those issues become level [1, 2] and the statement is not repeated.
    Only issues of the same statement are joined."""
    out = [dict(i) for i in l1]
    l2 = list({(s["kind"], s.get("statement") or s["text"]): s for s in l2}.values())  # named twice
    for s in l2:
        key = s.get("statement") or s["text"]
        same = [i for i in out if i["kind"] in ("value", "uncited") and i.get("level") != [2]
                and (i.get("statement") or i["text"]) == key]
        if same:
            for i in same:
                i["level"] = [1, 2]
        else:
            out.append(s)
    return out


def public(check: dict | None, created_at=None) -> dict | None:
    """What the browser gets: never the hidden answer; a check left pending too long is unavailable."""
    if not check:
        return None
    out = {k: v for k, v in check.items() if k != "hidden_answer"}
    if out.get("level2") == "pending" and created_at is not None:
        from app.models.base import utcnow

        created = created_at if created_at.tzinfo else created_at.replace(tzinfo=utcnow().tzinfo)
        if (utcnow() - created).total_seconds() > PENDING_TIMEOUT_S:
            out["level2"] = "unavailable"
    return out


def history_note(check: dict | None) -> str:
    """Added to a flagged answer when it goes back to the LLM as history, so the error does not spread."""
    issues = (check or {}).get("issues") or []
    if (check or {}).get("hidden"):  # a hidden answer is already replaced by a plain note
        return ""
    if not issues:
        if (check or {}).get("level2") in ("pending", "unavailable"):
            # Not (yet) checked: the model must not take it as verified when it answers the follow-up.
            return ("\n\n[Automatic check: this answer has not been checked against the sources. "
                    "Do not rely on it; answer only from the passages.]")
        return ""
    parts = [i["text"] for i in issues if i.get("text")][:5]  # values, unsupported and uncited statements
    what = "; ".join(f'"{p[:120]}"' for p in parts) or "statements without a source"
    return (f"\n\n[Automatic check: this answer contained content not found in the sources ({what}). "
            "Do not rely on it; answer only from the passages.]")
