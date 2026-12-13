import { Fragment, useEffect, useState } from "react";
import type { ReactNode } from "react";
import type { ChatMessage, Citation, Progress } from "../../api/types";
import { Icon } from "../../components/Icon";
import { modelName } from "../../components/modelName";
import { useCurrentTenant } from "../../auth/currentTenant";
import { Markdown, placedMarks } from "../../components/Markdown";
import { CheckMark, CheckNotes, checkMarks, markedIssues } from "./CheckNotes";
import { recordLinks, SourcesBar } from "./Sources";

/** Pages of the live records cited by an answer: the only addresses shown as links in it. */
function recordUrls(citations: Citation[]): Set<string> | undefined {
  const urls = citations.flatMap((c) => (c.kind === "integration" ? recordLinks(c).map(([, url]) => url) : []));
  return urls.length ? new Set(urls) : undefined;
}

/** A question: Copy puts it on the clipboard, Edit puts it in the box below to change and ask again
 * (the answer above stays). Both absent while it is being answered or in a shared chat. */
/** A question: Copy always; Edit puts it back in the box, greyed while an answer is being written
 * (0.10.0; both were hidden then, and the row changed height when they came back). */
export function UserMessage({ m, onEdit, busy = false }: { m: Pick<ChatMessage, "content"> & { created_at?: string }; onEdit?: (text: string) => void; busy?: boolean }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="msg-user">
      <div className="bubble">{m.content}</div>
      <div className="msg-user-meta">
        <div className="msg-user-actions">
          <button type="button" className="icon-btn" aria-label="Copy question" title="Copy"
            onClick={() => { navigator.clipboard?.writeText(m.content).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500); }).catch(() => undefined); }}>
            <Icon name={copied ? "check" : "copy"} size={15} />
          </button>
          {onEdit && (
            <button type="button" className="icon-btn" aria-label="Edit question" title={busy ? "Wait for the answer" : "Edit"}
              disabled={busy} onClick={() => onEdit(m.content)}>
              <Icon name="pencil" size={15} />
            </button>
          )}
        </div>
        {m.created_at && <time className="msg-time" dateTime={m.created_at} title={new Date(m.created_at).toLocaleString()}>{timeText(m.created_at)}</time>}
      </div>
    </div>
  );
}

/** When a message was written: "17:43" today, "3 Dec, 17:43" otherwise (0.9.13). */
export function timeText(iso: string, now: Date = new Date()): string {
  const d = new Date(iso);
  const hm = d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  return d.toDateString() === now.toDateString() ? hm
    : `${d.toLocaleDateString(undefined, { day: "numeric", month: "short", ...(d.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}) })}, ${hm}`;
}

interface Props {
  m: ChatMessage;
  onFollowup?: (q: string) => void;   // absent: read-only (a shared chat)
  onFeedback?: (value: 1 | -1 | null) => void;
  onRetry?: () => void;
  busy: boolean;
  onSources: (n: number | null) => void; // open the sources panel (on section n)
  sourcesOpen: boolean;
}

export function AssistantMessage({ m, onFollowup, onFeedback, onRetry, busy, onSources, sourcesOpen }: Props) {
  // Source labels shown in italics: the answer's sources and every customer the user sees, so a
  // customer named in an answer that cites only the General Knowledge Base is a label too.
  const { tenants } = useCurrentTenant();
  // Source labels, in italics in the text: customers and the documents cited (also without extension).
  const docs = (m.citations ?? []).map((c) => c.document).filter(Boolean);
  const names = [...m.tenants, ...tenants.map((t) => t.name), ...docs,
    ...docs.map((d) => d.replace(/\.\w{2,5}$/, "")).filter((d) => d.length > 3)];
  const [copied, setCopied] = useState(false);
  // [n] in the text: open the sources panel on that section.
  const toggle = (n: number) => onSources(n);

  if (m.status === "error") {
    return (
      <div className="msg-assistant">
        <div className="answer-error">
          <Icon name="alert" />
          <div style={{ flex: 1 }}>{m.content}</div>
          {onRetry && <button className="btn btn-sm" disabled={busy} onClick={onRetry}><Icon name="refresh" />Retry</button>}
        </div>
      </div>
    );
  }

  const cite = (n: number | number[], key: string) => {
    const nums = (Array.isArray(n) ? n : [n]).filter((x) => m.citations.some((c) => c.n === x));
    if (!nums.length) return null;
    if (nums.length === 1) return <button key={key} type="button" className="cite" aria-label={`Source ${nums[0]}`} onClick={() => toggle(nums[0])}>{nums[0]}</button>;
    // Several sources side by side: one chip ("2–6"), which opens the first of them in Sources.
    return <button key={key} type="button" className="cite" aria-label={`Sources ${nums.join(", ")}`} title={`Sources ${nums.join(", ")}`}
      onClick={() => toggle(nums[0])}>{rangeText(nums)}</button>;
  };

  // Answer check: each problem underlined in the text; pointing at the underline shows it (0.9.18).
  // The citations after each mark come with its (invisible) flag token, rendered after the mark.
  const issues = markedIssues(m.check);
  const marks = checkMarks(m.check);
  const markCites: number[][] = [];
  const citesOf = (k: number) => { const i = issues[k]; const c = markCites[k] ?? []; return i?.wrong_source && i.cites ? i.cites : c.length ? c : i?.cites ?? []; };
  const flag = (k: number, cites: number[]) => { markCites[k] = cites; return null; };
  const mark = (k: number, children: ReactNode, key: string) =>
    issues[k] ? <CheckMark key={key} issue={issues[k]} cites={() => citesOf(k)} onPassage={(n) => toggle(n)}>{children}</CheckMark> : <mark key={key} className="check-mark">{children}</mark>;

  return (
    // Feedback, copy and the time sit under the card, as Copy and Edit under a question (0.9.11); the model line is inside it, bottom right (0.9.15).
    <div className="answer-wrap">
    <div className="msg-assistant answer-card">
      <div className="answer-meta">
        {m.tenants.map((t, i) => (
          <Fragment key={t}>
            {i > 0 && <span className="answer-scope-sep" aria-hidden="true" />}
            <span className="answer-scope">{t}</span>
          </Fragment>
        ))}
        {m.status === "not_found" && !m.guide && <span className="answer-flag">Not found</span>}
        {m.status === "declined" && <span className="answer-flag">Declined</span>}
      </div>
      <div className={(m.status === "not_found" && !m.guide) || m.status === "declined" ? "answer not-found" : "answer"}>
        <Markdown source={m.content} cite={cite} marks={marks} flag={flag} mark={mark} links={recordUrls(m.citations)} names={names}
          tables={{ label: m.tenants.length === 1 ? m.tenants[0] : "customers", when: new Date(m.created_at) }} />
      </div>
      {m.citations.length > 0 && (
        <SourcesBar citations={m.citations} active={sourcesOpen} onOpen={() => onSources(null)} />
      )}
      <CheckNotes check={m.check} placed={marks.length ? placedMarks(m.content, marks) : []} />
      {m.followups.length > 0 && onFollowup && (
        <div className="followups-block" role="group" aria-labelledby={`followups-${m.id}`}>
          <div className="followups-label" id={`followups-${m.id}`}>Follow-up:</div>
          <div className="followups">
            {m.followups.map((f) => (
              <button key={f} type="button" className="followup" disabled={busy} onClick={() => onFollowup(f)}>
                <Icon name="chevronRight" size={14} />{f}
              </button>
            ))}
          </div>
        </div>
      )}
      {m.provider_name && (
        <div className="answer-model-line">
          <span className="muted small answer-model" title={m.model ?? ""}>
            {modelName(m.model, m.provider_name)}
            {m.latency_ms != null && <span title="Time to answer: search, reading and writing"> · {seconds(m.latency_ms)}</span>}
            {m.check?.checker && m.check.level2 !== "off" ? (m.check.checker.model === m.model
              ? <span title="No separate model checks the answers: the model that wrote this answer re-read it against its sources."> · self-checked by {modelName(m.check.checker.model, m.check.checker.name)}</span>
              : ` · checked by ${modelName(m.check.checker.model, m.check.checker.name)}`) : ""}
          </span>
        </div>
      )}
    </div>
      <div className="answer-foot">
        {onFeedback && <>
          <button className={`icon-btn${m.feedback === 1 ? " on" : ""}`} style={{ border: 0 }} aria-label="Helpful" aria-pressed={m.feedback === 1}
            onClick={() => onFeedback(m.feedback === 1 ? null : 1)}><Icon name="thumbUp" size={15} /></button>
          <button className={`icon-btn fb-down${m.feedback === -1 ? " on" : ""}`} style={{ border: 0 }} aria-label="Not helpful" aria-pressed={m.feedback === -1}
            onClick={() => onFeedback(m.feedback === -1 ? null : -1)}><Icon name="thumbDown" size={15} /></button>
        </>}
        <button className="icon-btn" style={{ border: 0 }} aria-label="Copy answer"
          onClick={() => { navigator.clipboard?.writeText(m.content).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500); }).catch(() => undefined); }}>
          <Icon name={copied ? "check" : "copy"} size={15} />
        </button>
        <time className="msg-time" dateTime={m.created_at} title={new Date(m.created_at).toLocaleString()}>{timeText(m.created_at)}</time>
      </div>
    </div>
  );
}

/** What Mentis is doing on an answer being written: the step the server recorded, never a guess. */
export function progressText(progress: Progress | null | undefined, scope: string): string {
  switch (progress) {
    case "queued": return "Waiting to start…";
    case "integrations": return "Reading the customer's tools…";
    case "rerank": return "Reading the best passages…";
    case "more": return "Looking for what is missing…";
    case "write": return "Writing the answer…";
    case "gaps": return "Searching for what the answer says is missing…";
    case "check": return "Checking the answer against the sources…";
    case "rewrite": return "Writing the answer again…";
    default: return `Searching the documentation of ${scope}…`;
  }
}

/** The step shown while the question is being sent: the server's first step ("queued"), so the text
 * does not go Searching → Waiting to start → Searching when the server's first reply arrives. */
export const SENDING: Progress = "queued";

/** An answer being written: its current step and the seconds since the question. */
export function Thinking({ scope, progress, since }: { scope: string; progress?: Progress | null; since?: string }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!since) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [since]);
  const elapsed = since ? Math.max(0, Math.round((now - Date.parse(since)) / 1000)) : null;
  return (
    <div className="msg-assistant">
      <div className="thinking" role="status">
        <span className="dots"><i /><i /><i /></span>{progressText(progress, scope)}
        {elapsed !== null && elapsed >= 5 && <span className="thinking-time">{elapsed} s</span>}
      </div>
    </div>
  );
}


/** "2–6" for a run, "1, 3" for apart, "1–3, 7" mixed: sorted, without repeats. */
export function rangeText(nums: number[]): string {
  const sorted = [...new Set(nums)].sort((a, b) => a - b);
  const parts: string[] = [];
  for (let i = 0; i < sorted.length; i++) {
    let j = i;
    while (j + 1 < sorted.length && sorted[j + 1] === sorted[j] + 1) j++;
    parts.push(j - i >= 2 ? `${sorted[i]}–${sorted[j]}` : sorted.slice(i, j + 1).join(", "));
    i = j;
  }
  return parts.join(", ");
}


/** "4.5 s" under ten seconds, "62 s" above. */
function seconds(ms: number): string {
  return ms < 10000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms / 1000)} s`;
}
