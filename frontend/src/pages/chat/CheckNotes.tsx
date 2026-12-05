import type { Mark } from "../../components/Markdown";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { ReactNode } from "react";
import type { AnswerCheck, CheckIssue } from "../../api/types";
import { Icon } from "../../components/Icon";

/** "Level 1", "Level 2" or "Level 1 + 2": which check found the problem (to report it). */
const levelText = (lv: number[]) => (lv.length > 1 ? "Level 1 + 2" : `Level ${lv[0]}`);

/** The checker's reason as a sentence: "not in the passage" -> "Not in the passage." */
const reasonText = (r: string) => { const t = r.trim(); return t ? t[0].toUpperCase() + t.slice(1) + (/[.!?]$/.test(t) ? "" : ".") : ""; };

const nums = (ns: number[]) => ns.map((n) => `[${n}]`).join(" ");

function title(i: CheckIssue): string {
  if (i.kind === "value") {
    if (i.elsewhere) return "Value of another fact";
    if (i.value_kind === "role") return "Value of another row";
    if (i.value_kind === "command") return "Command not as in the sources";
    if (i.value_kind === "name") return i.documented ? "Name from another document" : "Name not in the sources";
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
    if (i.documented) return `“${i.text}” is written in another document of the customer, not in the passage this statement cites: check that it belongs here.`;
    return `“${i.text}” is not in the passage it cites${i.expected ? `: the source says ${i.expected}` : ""}.`;
  }
  if (i.kind === "statement") return i.reason ? reasonText(i.reason) : "The passage it cites does not support this statement.";
  return "This statement cites no passage, so it could not be checked.";
}

/** Issues shown in the text (a mark and a flag): everything but "no citations at all". */
export const markedIssues = (c?: AnswerCheck | null) => (c && !c.hidden ? c.issues.filter((i) => i.kind !== "no_citations" && i.text) : []);

/** Texts to underline in the answer, in the order of markedIssues. */
export const checkMarks = (c?: AnswerCheck | null): Mark[] => markedIssues(c).map((i) => ({ text: i.text, within: i.statement, spans: i.spans }));

/** An underlined finding (0.9.18, the ⚠ after the statement before): pointing at it, or tapping or
 * focusing it, shows what the check found about this value or statement. The box is drawn over the
 * page (0.10.0), so a table's scrolling frame or the card's edge never cuts it. */
export function CheckMark({ issue, cites, children, onPassage }: { issue: CheckIssue; cites: () => number[]; children: ReactNode; onPassage?: (n: number) => void }) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ top: number; left: number; width: number } | null>(null);
  const pinned = useRef(false);
  const box = useRef<HTMLElement>(null);
  const pop = useRef<HTMLSpanElement>(null);
  const leaving = useRef<number | undefined>(undefined);
  const inside = (t: EventTarget | null) => !!t && (box.current?.contains(t as Node) || pop.current?.contains(t as Node));
  const shut = () => { pinned.current = false; setOpen(false); };
  useEffect(() => {
    if (!open) return;
    const place = () => {
      const r = box.current?.getBoundingClientRect();
      if (!r) return;
      // Under the mark, moved left as needed to stay inside the window (phones too).
      const width = Math.min(340, window.innerWidth * 0.8);
      setPos({ top: r.bottom + 6, left: Math.max(12, Math.min(r.left - 6, window.innerWidth - width - 12)), width });
    };
    place();
    const close = (e: Event) => { if (e instanceof KeyboardEvent ? e.key === "Escape" : !inside(e.target)) shut(); };
    document.addEventListener("pointerdown", close); // pointer: also taps on phones (iOS sends no mousedown there)
    document.addEventListener("keydown", close);
    window.addEventListener("scroll", place, true); // the chat and tables scroll: the box follows its mark
    window.addEventListener("resize", place);
    return () => {
      document.removeEventListener("pointerdown", close); document.removeEventListener("keydown", close);
      window.removeEventListener("scroll", place, true); window.removeEventListener("resize", place);
    };
  }, [open]);
  const enter = () => { window.clearTimeout(leaving.current); setOpen(true); };
  const leave = () => { if (!pinned.current) leaving.current = window.setTimeout(() => setOpen(false), 150); };
  const toggle = () => { pinned.current = !pinned.current || !open; setOpen(pinned.current); };
  const n = open ? cites() : [];
  return (
    <mark className={`check-mark${issue.documented ? " soft" : ""}${open ? " on" : ""}`} ref={box} tabIndex={0} role="button" aria-expanded={open}
      aria-label={`${levelText(issue.level)}: ${title(issue)}`}
      onMouseEnter={enter} onMouseLeave={leave}
      onClick={toggle}
      onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); } }}
      onBlur={(e) => { if (!inside(e.relatedTarget)) shut(); }}>
      {children}
      {open && pos && createPortal(
        <span className="check-pop" ref={pop} role="dialog" aria-label={title(issue)}
          style={{ position: "fixed", top: pos.top, left: pos.left, width: pos.width, right: "auto" }}
          onMouseEnter={enter} onMouseLeave={leave}
          // Drawn over the page but still inside the mark for React: its clicks and keys must not reach
          // the mark, which would open it again ("Open passage" left the box over the passage).
          onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
          <span className="check-pop-title">{levelText(issue.level)} · {title(issue)}</span>
          <span>{detail(issue)}</span>
          {n.length > 0 && onPassage && (
            <button type="button" className="check-open" onClick={() => { shut(); onPassage(n[0]); }}>Open passage {n[0]} ›</button>
          )}
        </span>, document.body)}
    </mark>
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

/** The quiet line under an answer. Each problem is underlined in the text (pointing at it shows it); here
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
  // A name written in another document of the customer is a note, not a warning (0.9.18).
  const inText = new Set(marked.filter((i, k) => placed?.[k] && !i.documented).map((i) => i.statement ?? i.text)).size;
  const fromOther = marked.filter((i, k) => placed?.[k] && i.documented).length;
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
      {fromOther > 0 && (
        <div className="check-line muted"><Icon name="file" size={13} /><span>{fromOther === 1 ? "1 name comes" : `${fromOther} names come`} from another document of the customer, not from the cited passage.</span></div>
      )}
      {loose.map((i, k) => (
        <Line key={k} level={levelText(i.level)}>{title(i)}: “{i.text.length > 90 ? `${i.text.slice(0, 88)}…` : i.text}”. {detail(i)}</Line>
      ))}
      {(check.recited ?? []).map((r, k) => (
        <div key={`r${k}`} className="check-line muted"><Icon name="refresh" size={13} />
          <span>Source corrected by the check: “{r.text.length > 70 ? `${r.text.slice(0, 68)}…` : r.text}” now cites {nums(r.now)} (was {r.was.length ? nums(r.was) : "no source"}).</span></div>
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
