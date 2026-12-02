import type { Mark } from "../../components/Markdown";
import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import type { AnswerCheck, CheckIssue } from "../../api/types";
import { Icon } from "../../components/Icon";

/** "Level 1", "Level 2" or "Level 1 + 2": which check found the problem (to report it). */
const levelText = (lv: number[]) => (lv.length > 1 ? "Level 1 + 2" : `Level ${lv[0]}`);

/** The checker's reason as a sentence: "not in the passage" -> "Not in the passage." */
const reasonText = (r: string) => { const t = r.trim(); return t ? t[0].toUpperCase() + t.slice(1) + (/[.!?]$/.test(t) ? "" : ".") : ""; };

function title(i: CheckIssue): string {
  if (i.kind === "value") {
    if (i.elsewhere) return "Value of another fact";
    if (i.value_kind === "role") return "Value of another row";
    if (i.value_kind === "command") return "Command not as in the sources";
    if (i.value_kind === "name") return i.documented ? "Name not in the cited passage" : "Name not in the sources";
    if (i.value_kind === "url") return "Address not in the sources";
    return "Value not in the sources";
  }
  if (i.wrong_source) return "Wrong source cited";
  if (i.kind === "statement") return "Not supported by the sources";
  return "No source cited";
}

function detail(i: CheckIssue): string {
  if (i.kind === "value") {
    if (i.reason) return reasonText(i.reason);
    if (i.elsewhere) return `“${i.text}” is in the sources, but for another fact${i.expected ? `: here the source says ${i.expected}` : ""}.`;
    if (i.value_kind === "role") return `“${i.text}” belongs to another row of the source table${i.expected ? `: here it says ${i.expected}` : ""}.`;
    if (i.value_kind === "command") return i.expected ? `The source writes this command as: ${i.expected}.` : `“${i.text}” is not in the command the source gives.`;
    if (i.value_kind === "url") return "The answer gave an address no source has: it was removed.";
    if (i.documented) return `“${i.text}” is in the customer's documentation, but not in the passage this statement cites: check that it belongs here.`;
    return `“${i.text}” is not in the passage it cites${i.expected ? `: the source says ${i.expected}` : ""}.`;
  }
  if (i.kind === "statement") return i.reason ? reasonText(i.reason) : "The passage it cites does not support this statement.";
  return "This statement cites no passage, so it could not be checked.";
}

/** Issues shown in the text (a mark and a flag): everything but "no citations at all". */
export const markedIssues = (c?: AnswerCheck | null) => (c && !c.hidden ? c.issues.filter((i) => i.kind !== "no_citations" && i.text) : []);

/** Texts to underline in the answer, in the order of markedIssues. */
export const checkMarks = (c?: AnswerCheck | null): Mark[] => markedIssues(c).map((i) => ({ text: i.text, within: i.statement }));

/** The small ⚠ after a flagged statement (after its citations): hover or tap shows what the check found. */
export function CheckFlag({ issue, cites, onPassage }: { issue: CheckIssue; cites: number[]; onPassage?: (n: number) => void }) {
  const [open, setOpen] = useState(false);
  const pinned = useRef(false);
  const box = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !box.current?.contains(e.target as Node)) { pinned.current = false; setOpen(false); }
    };
    document.addEventListener("pointerdown", close); // pointer: also taps on phones (iOS sends no mousedown there)
    document.addEventListener("keydown", close);
    return () => { document.removeEventListener("pointerdown", close); document.removeEventListener("keydown", close); };
  }, [open]);
  return (
    <span className="check-flag" ref={box}
      onMouseEnter={() => setOpen(true)} onMouseLeave={() => { if (!pinned.current) setOpen(false); }}
      onBlur={(e) => { if (!box.current?.contains(e.relatedTarget as Node)) { pinned.current = false; setOpen(false); } }}>
      <button type="button" className="check-flag-btn" aria-label={`${levelText(issue.level)}: ${title(issue)}`} aria-expanded={open}
        onClick={() => { pinned.current = !pinned.current || !open; setOpen(pinned.current); }}>
        <Icon name="alert" size={12} />
      </button>
      {open && (
        <span className="check-pop" role="dialog" aria-label={title(issue)}>
          <span className="check-pop-title">{levelText(issue.level)} · {title(issue)}</span>
          <span>{detail(issue)}</span>
          {cites.length > 0 && onPassage && (
            <button type="button" className="check-open" onClick={() => { pinned.current = false; setOpen(false); onPassage(cites[0]); }}>Open passage {cites[0]} ›</button>
          )}
        </span>
      )}
    </span>
  );
}

function Line({ level, children }: { level?: string; children: ReactNode }) {
  return (
    <div className="check-line warn">
      <Icon name="alert" size={13} />
      {level && <span className="check-level">{level}</span>}
      <span>{children}</span>
    </div>
  );
}

/** The quiet line under an answer. Each problem is marked in the text (⚠ after the statement); here
 * one summary line, plus a full line only for a problem that could not be placed in the text. */
export function CheckNotes({ check, placed }: { check?: AnswerCheck | null; placed?: boolean[] }) {
  if (!check) return null;
  if (check.hidden) {
    return (
      <div className="check-notes">
        <div className="check-line muted"><span className="check-level">Level {check.issues.some((i) => i.level.includes(2)) ? "2" : "1"}</span>Answer hidden by the answer check.</div>
      </div>
    );
  }
  const marked = markedIssues(check);
  const language = check.issues.find((i) => i.kind === "language");
  const aboutSources = check.issues.filter((i) => i.kind !== "language");
  // Statements, not issues: two problems in one sentence are one statement to check.
  const inText = new Set(marked.filter((_, k) => placed?.[k]).map((i) => i.statement ?? i.text)).size;
  const loose = marked.filter((_, k) => !placed?.[k]);
  return (
    <div className="check-notes" aria-live="polite">
      {check.issues.some((i) => i.kind === "no_citations") && (
        <Line>Unverified answer: it cites no source. Check the documents before acting.</Line>
      )}
      {language && (
        <Line level={levelText(language.level)}>Written in {language.found ?? "another language"}, not in the language of the question{language.expected ? ` (${language.expected})` : ""}.</Line>
      )}
      {inText > 0 && (
        <Line>{inText === 1 ? "1 statement may not match the sources: check the marked one." : `${inText} statements may not match the sources: check the marked ones.`}</Line>
      )}
      {loose.map((i, k) => (
        <Line key={k} level={levelText(i.level)}>{title(i)}: “{i.text.length > 90 ? `${i.text.slice(0, 88)}…` : i.text}”. {detail(i)}</Line>
      ))}
      {check.rewritten && (
        <div className="check-line muted"><Icon name="refresh" size={13} /><span>A first draft did not match the sources and was written again.</span></div>
      )}
      {aboutSources.length === 0 && check.level2 === "ok" && !check.unchecked && (
        <div className="check-line ok"><Icon name="check" size={13} /><span>Matches the sources</span></div>
      )}
      {check.level2 === "ok" && !!check.unchecked && (
        <div className="check-line muted"><Icon name="alert" size={13} /><span className="check-level">Level 2</span>
          <span>{check.unchecked === 1 ? "1 statement was not checked" : `${check.unchecked} statements were not checked`} (answer too long): verify them in the sources.</span></div>
      )}
      {check.level2 === "pending" && (
        <div className="check-line muted"><span className="check-spin" aria-hidden="true" /><span>Checking against the sources…</span></div>
      )}
      {check.level2 === "unavailable" && (
        <div className="check-line muted"><Icon name="alert" size={13} /><span className="check-level">Level 2</span><span>Check not available: verify the sources before acting.</span></div>
      )}
    </div>
  );
}
