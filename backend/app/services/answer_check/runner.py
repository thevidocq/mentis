"""Answer check in the chat flow: before the answer is saved (level 1, and level 2 in "hide"
mode) and after it (level 2 in "warn" mode, as a background task)."""

import logging
import re
import uuid
from collections.abc import Callable

from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models import Chat, ChatMessage, Tenant
from app.services import all_customers, answer_check, answer_format, llm
from app.services.answer_check import values
from app.services.llm_config import checker_for
from app.services.logs import log_event

_log = logging.getLogger("mentis.answer_check")

HIDDEN_TEXT = ("Not found in {target}. An answer was written but did not match the sources, so it is not shown. "
               "Check the documents or ask in another way.")
UNCHECKED_TEXT = ("Not found in {target}. An answer was written but could not be checked (the answer check is not "
                  "available), so it is not shown. Try again later, or ask your admin about the answer check.")


def _tenant(db: Session, chat: Chat) -> Tenant | None:
    return db.get(Tenant, chat.scope_tenant_id) if chat.scope_tenant_id else None


def _customers(db: Session, chat: Chat) -> list[Tenant]:
    from app.services.answer import scope_tenants

    return scope_tenants(db, chat)[0]


def _mode(db: Session, chat: Chat, tenant: Tenant | None) -> str:
    """The customer's mode; an "All customers" chat takes the strictest of its customers."""
    if tenant is None and chat.scope_tenant_id is None:
        return all_customers.check_mode(_customers(db, chat))
    return answer_check.mode_of(tenant.settings if tenant else None)


def _checker(db: Session, tenant: Tenant | None, used: dict | None, chat: Chat | None = None) -> dict | None:
    """The checker model for this customer, with the customer's token limit for the check."""
    if tenant is None and chat is not None and chat.scope_tenant_id is None:
        return all_customers.checker(db, _customers(db, chat), used)
    cfg = checker_for(db, tenant, used)
    limit = (tenant.settings or {}).get("check_max_tokens") if tenant else None
    return {**cfg, "check_max_tokens": limit} if cfg and limit else cfg


def _checker_ref(cfg: dict | None) -> dict | None:
    return {"name": cfg["name"], "model": cfg["model"]} if cfg else None


def _run_level2(cfg: dict | None, result) -> tuple[list[dict], str, object]:
    """(issues, level2 state, verdict or None)."""
    if cfg is None:
        return [], "unavailable", None
    try:
        issues, verdict = answer_check.level2(cfg, result.content, answer_check.labelled(result.passage_texts, result.citations),
                                              names=getattr(result, "source_names", None), units=getattr(result, "units", None),
                                              context=getattr(result, "name_context", None), question=getattr(result, "question", None))
        # "Matches the sources" needs the checker to have read the answer: with nothing it could
        # check against, the answer is not verified.
        return issues, "ok" if verdict.checked else "unavailable", verdict
    except llm.LLMError as e:
        _log.warning("answer check (level 2) not available: %s", e)
        return [], "unavailable", None
    except Exception:  # noqa: BLE001 - a broken check must never break the chat
        _log.exception("answer check (level 2) failed")
        return [], "unavailable", None


def recite(db: Session, chat: Chat, result, l1: list[dict], l2: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    """Statements level 2 found in another passage of the answer (answer_check.level2, `moved`) get
    those sources: the answer's blocks, text, Sources and statements are rebuilt, level 1 runs again on
    them (a value now in its cited passage is no longer flagged) and those level-2 issues are dropped.
    Returns level 1's issues, the remaining level-2 issues, and what changed ({at, text, was, now}),
    kept with the check and shown under the answer: a source corrected is said, never silent (0.10.1).
    An answer without blocks cannot be rebuilt: its issues stay ("Wrong source cited")."""
    blocks = getattr(result, "blocks", None)
    moved = [i for i in l2 if i.get("moved")]
    if not moved or not blocks:
        return l1, l2, []
    done = []
    for i in moved:
        was = answer_format.recite(blocks, i.get("at", ""), i["cites"])
        if was is not None:
            done.append((i, was))
    if not done:
        return l1, l2, []
    result.content = answer_format.render(blocks)
    have = {int(c["n"]): c for c in result.citations or [] if isinstance(c, dict) and c.get("n") is not None}
    every = getattr(result, "all_citations", None) or {}
    result.citations = [have.get(n) or every[n] for n in answer_format.cited_order(result.content) if n in have or n in every]
    result.units = answer_check.units.from_blocks(blocks)
    l1 = documented_names(db, chat, result, question_values(result, _run_level1(result)))
    gone = {id(i) for i, _ in done}
    recited = [{"at": i["at"], "text": (i.get("statement") or i["text"])[:300], "was": was, "now": i["cites"]} for i, was in done]
    _log.info("answer check: %d source(s) corrected by level 2", len(recited))
    return l1, [i for i in l2 if id(i) not in gone], recited


def add_sources(citations: list[dict], issues: list[dict], every: dict[int, dict]) -> list[dict]:
    """The passages a wrong citation points to that the answer cited nowhere (0.10.1): added to its
    Sources, so "Open passage" opens the passage that states it."""
    have = {int(c["n"]) for c in citations if isinstance(c, dict) and c.get("n") is not None}
    want = sorted({n for i in issues if i.get("wrong_source") for n in i.get("cites") or [] if n not in have and n in every})
    return [every[n] for n in want]


def _unchecked(verdict) -> dict:
    """Statements of a very long answer the checker never saw: shown, never reported as matching."""
    n = getattr(verdict, "unchecked", 0)
    return {"unchecked": n} if n else {}


def _too_long(verdict) -> list[dict]:
    return [{"level": [2], "kind": "unchecked", "text": ""}] if getattr(verdict, "unchecked", 0) else []


def _problem(issue: dict) -> str:
    """One issue as the model should read it, with the reason, so the second answer fixes it. The
    quoted text comes from the draft and the checker: neutralised like passages (prompts.data_text)."""
    from app.services.prompts import data_text

    kind, text = issue.get("kind"), data_text(issue.get("text") or "")
    issue = {**issue, "reason": data_text(issue["reason"]) if issue.get("reason") else issue.get("reason")}
    if kind == "value":
        return f'the value "{text}" is not in the passages it cites'
    if kind == "uncited":
        return f'"{text}" has no citation'
    if kind == "no_citations":
        return "the answer cites no passage"
    if kind == "language":
        return f"the answer is written in {issue.get('found')}: write it in {issue.get('expected')}"
    if issue.get("wrong_source"):
        return f'"{text}" cites the wrong passage ({issue["reason"]}): cite the right one'
    if kind == "unchecked":
        return "the answer has more statements than can be checked: answer more briefly"
    return f'"{text}" is not supported by its cited passages' + (f" ({issue['reason']})" if issue.get("reason") else "")


def _run_level1(result) -> list[dict]:
    try:
        units = getattr(result, "units", None)
        issues = answer_check.level1(result.content, result.citations, result.passage_texts,
                                     general=getattr(result, "general_passages", None) or set(),
                                     names=getattr(result, "source_names", None), units=units)
        issues += answer_check.language(result.content, getattr(result, "language", None), units)
        if getattr(result, "cut", False):
            # The last statement of an answer cut by the token limit lost its citation to the cut, not
            # to the model: flagging it would blame the sources (the answer already says it was cut).
            units = units if units is not None else answer_check.units.split(result.content)
            last = units[-1].raw if units else None
            issues = [i for i in issues if not (i["kind"] == "uncited" and i["text"] == last)]
        return issues
    except Exception:  # noqa: BLE001 - same: level 1 is pure code, but never trusted to be bug-free
        _log.exception("answer check (level 1) failed")
        return []


def _log_check(db: Session, chat: Chat, check: dict, cfg: dict | None, verdict, mode: str, commit: bool = True) -> None:
    levels = sorted({lv for i in check["issues"] for lv in i["level"]})
    log_event(db, "chat.checked", kind="system", level="warning" if check["issues"] else "info",
              tenant_id=chat.scope_tenant_id, target=str(chat.id),
              detail={"mode": mode, "level2": check["level2"], "issues": len(check["issues"]), "found_by": levels,
                      "kinds": sorted({i.get("kind") for i in check["issues"] if i.get("kind")}),
                      "soft": sum(1 for i in check["issues"] if i.get("soft")),
                      "documented_names": sum(1 for i in check["issues"] if i.get("documented")),
                      "from_question": sum(1 for i in check["issues"] if i.get("from_question")),
                      "recited": check.get("recited", []),
                      "rewritten": bool(check.get("rewritten")), "unchecked": check.get("unchecked", 0),
                      "hidden": check.get("hidden", False), "provider": cfg["name"] if cfg and verdict else None,
                      "provider_id": cfg.get("id") if cfg and verdict else None,
                      "model": cfg["model"] if cfg and verdict else None,
                      "input_tokens": getattr(verdict, "input_tokens", 0), "output_tokens": getattr(verdict, "output_tokens", 0),
                      "latency_ms": getattr(verdict, "latency_ms", None)}, commit=commit)


EVIDENCE_CHARS = 300  # a line of context for level 2


def _flat(text: str) -> str:
    return " ".join(values.normalize(text).split()).lower()


def _line_with(text: str, name: str) -> str | None:
    """The line (sentence, table row, title) of a text that writes `name`, as evidence for level 2."""
    key = _flat(name)
    for line in (text or "").split("\n"):
        if key in _flat(line):
            return " ".join(line.split())[:EVIDENCE_CHARS]
    return None


def _in_documentation(db: Session, chat: Chat, name: str) -> tuple[str, str] | None:
    """(document name, line) of a document in use of the chat's customers that writes this name
    (any page, not only the passages of this answer)."""
    from sqlalchemy import func, select

    from app.models import Chunk, Document, DocumentVersion, VersionStatus

    tenant_ids = [t.id for t in _customers(db, chat)]
    if not tenant_ids:
        return None
    row = db.execute(select(Document.name, Chunk.text).join(DocumentVersion, DocumentVersion.id == Chunk.version_id)
                     .join(Document, Document.id == DocumentVersion.document_id)
                     .where(Chunk.tenant_id.in_(tenant_ids), DocumentVersion.is_active.is_(True),
                            DocumentVersion.status == VersionStatus.READY,
                            func.lower(Chunk.text).contains(name.lower(), autoescape=True)).limit(1)).first()
    if row is None:
        return None
    return row[0], _line_with(row[1], name) or name


def documented_names(db: Session, chat: Chat, result, issues: list[dict]) -> list[dict]:
    """A name the statement's own passages do not write is "not in the sources". When another
    passage of this answer, or another document of the chat's customers, writes it (the customer's
    company name, a contact on another page), the name is not invented: whether the statement uses
    it rightly is a matter of reading, so the issue becomes soft and level 2 settles it, with the
    line that writes the name as context (`result.name_context`: "Policy ... – Nordica Trasporti"
    tells the checker the name is the customer's own). A name no document writes stays hard."""
    names = [i for i in issues if i.get("kind") == "value" and i.get("value_kind") == "name" and not i.get("soft")]
    if not names:
        return issues
    context: dict[str, tuple[str | None, str]] = {}
    try:
        texts = getattr(result, "passage_texts", None) or {}
        for i in names:
            key = " ".join(i["text"].split())
            if key in context:
                continue
            line = next((ln for ln in (_line_with(t, key) for t in texts.values()) if ln), None)
            found = (None, line) if line else _in_documentation(db, chat, key)
            if found:
                context[key] = found
    except Exception:  # noqa: BLE001 - only a help for the check: on error the issue stays as it is
        _log.exception("answer check: looking up names in the documentation failed")
        return issues
    result.name_context = [{"name": k, "document": d, "line": ln} for k, (d, ln) in context.items()]
    return [{**i, "soft": True, "documented": True} if i in names and " ".join(i["text"].split()) in context else i
            for i in issues]


def question_values(result, issues: list[dict]) -> list[dict]:
    """A value or name the user's question gives ("Una P2 su 8 host: che severità diventa?") is the
    user's premise: the answer repeats it ("Con 8 host la soglia di 5 è superata"), no passage writes
    it. Such an issue becomes soft, marked `from_question`, and level 2, which reads the question,
    settles whether the rule applied to it is the passages' one."""
    question = _flat(getattr(result, "question", None) or "")
    if not question:
        return issues

    def given(text: str) -> bool:
        return re.search(rf"(?<![\w.]){re.escape(_flat(text))}(?![\w]|\.\d)", question) is not None

    return [{**i, "soft": True, "from_question": True}
            if i.get("kind") == "value" and not i.get("soft") and i.get("text") and given(i["text"]) else i
            for i in issues]


def _customer_names(db: Session) -> list[str]:
    from sqlalchemy import select

    from app.models import Tenant

    try:
        return [n for n in db.scalars(select(Tenant.name)) if n]
    except Exception:  # noqa: BLE001 - only a help for the check
        return []


def _with_documents(names: list[str], result) -> list[str]:
    """The names of the documents cited are labels too ("ScalpGuard Rapporto.docx", "Procedura #2"):
    a digit in them is not a value to check."""
    docs = [c.get("document") for c in getattr(result, "citations", None) or [] if c.get("document")]
    return list(dict.fromkeys([*names, *docs]))


def before_save(db: Session, chat: Chat, question: str, first: bool, result, regenerate: Callable[[str], object],
                progress=None):
    """Returns (result to save, check, run level 2 later?). Only answers with status ok are checked.
    `progress(stage)`: records "check" and "rewrite" as they start (services/answer_progress)."""
    report = progress or (lambda _stage: None)
    if result.status != "ok":
        return result, None, False
    # Every customer's name is a label wherever it appears ("la documentazione di Customer #2 non..."),
    # also in an answer that cites only the General Knowledge Base: never a value to check.
    names = _customer_names(db)
    result.source_names = _with_documents(names, result)
    tenant = _tenant(db, chat)
    mode = _mode(db, chat, tenant)
    cfg = _checker(db, tenant, result.used, chat) if mode != "off" else None
    report("check")
    l1 = documented_names(db, chat, result, question_values(result, _run_level1(result)))
    if mode == "off":
        check = {"level2": "off", "issues": l1, "checker": None}
        _log_check(db, chat, check, None, None, mode, commit=False)
        return result, check, False
    if mode == "warn":
        return result, {"level2": "pending", "issues": l1, "checker": _checker_ref(cfg)}, True

    # "hide": check now; a failing answer is written again once, then hidden. Statements the checker
    # could not read (a very long answer) count as a failure, and so does a checker that is not
    # available: hide mode shows only checked answers, it never fails open.
    l2, state, verdict = _run_level2(cfg, result)
    l1, l2, recited = recite(db, chat, result, l1, l2)
    if state == "unavailable" and not l1:
        # Nothing wrong found, but nothing verified either: hidden as unchecked (never fails open).
        return (*_hide(db, chat, tenant, result, l1, cfg, verdict, mode, state, UNCHECKED_TEXT), False)
    # Level 1 found problems (no citations, a wrong value): written again with them, whatever the checker.
    issues = answer_check.merge(answer_check.settle(l1, l2, verdict), l2) + _too_long(verdict)
    if issues:
        problems = "; ".join(_problem(i) for i in issues)[:900]
        report("rewrite")
        try:
            second = regenerate(problems)
        except Exception:  # noqa: BLE001 - no second answer: the first one stays hidden
            _log.warning("answer check: rewriting the answer failed", exc_info=True)
            second = None
        if second is not None:
            second.source_names = _with_documents(names, second)
        if second is not None and second.status == "ok":
            l1b = documented_names(db, chat, second, question_values(second, _run_level1(second)))
            l2b, state, verdict = _run_level2(cfg, second)
            l1b, l2b, recited = recite(db, chat, second, l1b, l2b)
            if state == "unavailable":
                text = HIDDEN_TEXT if l1b else UNCHECKED_TEXT
                return (*_hide(db, chat, tenant, second, l1b, cfg, verdict, mode, state, text), False)
            issues_b = answer_check.merge(answer_check.settle(l1b, l2b, verdict), l2b) + _too_long(verdict)
            if not issues_b:
                check = {"level2": state, "issues": [], "checker": _checker_ref(cfg), "rewritten": True, **_unchecked(verdict),
                         **({"recited": recited} if recited else {})}
                _log_check(db, chat, check, cfg, verdict, mode, commit=False)
                return second, check, False
            issues = issues_b
            result = second
        return (*_hide(db, chat, tenant, result, issues, cfg, verdict, mode, state, HIDDEN_TEXT), False)
    check = {"level2": state, "issues": [], "checker": _checker_ref(cfg), **_unchecked(verdict),
             **({"recited": recited} if recited else {})}
    _log_check(db, chat, check, cfg, verdict, mode, commit=False)
    return result, check, False


def _hide(db, chat, tenant, result, issues, cfg, verdict, mode, state, text):
    """The answer replaced by a "Not found" note; its text kept for audit only."""
    hidden = result.content
    target = "the documentation of " + (tenant.name if tenant else "your customers")
    result.status, result.content = "not_found", text.format(target=target)
    result.citations, result.followups = [], []
    result.title = None  # the hidden draft must not name the chat either (the question does)
    check = {"level2": state, "issues": [{k: v for k, v in i.items() if k in ("level", "kind")} for i in issues],
             "checker": _checker_ref(cfg), "hidden": True, "hidden_answer": hidden}
    _log_check(db, chat, check, cfg, verdict, mode, commit=False)
    return result, check


def after_save(message_id: uuid.UUID, chat_id: uuid.UUID, result) -> None:
    """Level 2 of an answer already shown ("warn"): runs after the response, in its own session."""
    db = next(get_db())
    try:
        msg, chat = db.get(ChatMessage, message_id), db.get(Chat, chat_id)
        if msg is None or chat is None or not msg.check:
            return
        cfg = _checker(db, _tenant(db, chat), result.used, chat)
        content = msg.content
        db.rollback()  # no transaction is held while the checker runs (it may take minutes)
        l2, state, verdict = _run_level2(cfg, result)
        # Read the message again, locked: it may have been removed meanwhile (a source deleted). Its
        # current check is the base; a removed answer keeps no issue quoting its old text.
        msg = db.get(ChatMessage, message_id, with_for_update=True, populate_existing=True)
        if msg is None or not msg.check or msg.check.get("redacted") or msg.content != content:
            db.rollback()
            return
        l1 = msg.check.get("issues") or []
        rendered = result.content
        recited = []
        if msg.content.startswith(rendered):
            # The answer as stored = its blocks rendered + what was added after the check (live links, notes).
            l1, l2, recited = recite(db, chat, result, l1, l2)
        check = {**msg.check, "level2": state,
                 "issues": answer_check.merge(answer_check.settle(l1, l2, verdict), l2),
                 **_unchecked(verdict)}
        if recited:
            msg.content = result.content + msg.content[len(rendered):]
            msg.citations = result.citations
            check = {**check, "recited": recited, "blocks": answer_format.dump(result.blocks)}
        msg.check = check
        added = add_sources(msg.citations or [], check["issues"], getattr(result, "all_citations", None) or {})
        if added:
            msg.citations = [*(msg.citations or []), *added]
        db.commit()
        _log_check(db, chat, check, cfg, verdict, "warn")
    except Exception:  # noqa: BLE001 - a failed check must never break the chat
        _log.exception("answer check failed")
        db.rollback()
        msg = db.get(ChatMessage, message_id, with_for_update=True, populate_existing=True)
        if msg is not None and msg.check and not msg.check.get("redacted"):
            msg.check = {**msg.check, "level2": "unavailable"}
            db.commit()
    finally:
        db.close()
