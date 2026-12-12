// Minimal Markdown renderer for the help pages: builds React elements, never injects HTML.
// Supports: # ## ### headings, paragraphs, - and 1. lists (one nested level, 4 spaces),
// > notes, ``` code blocks, | tables |, **bold**, *italic* and `code` inline.
// With `cite`, [n] markers in chat answers become citation links. With `marks`, those exact
// passages of the source are underlined (answer check findings); with `mark`, each underline is
// rendered by the caller (k = index in `marks`), with `flag`, a marker follows its citations. With `links`, [text](url) becomes
// a link only when url is one of them (the pages of live records); any other address stays text.
// With `tables` (answers), every table has a Download CSV button (components/tableCsv).

import { ReactNode } from "react";
import { Icon } from "./Icon";
import { csvFileName, downloadCsv } from "./tableCsv";

// A citation, or several written side by side ("[2][3][4]"), which show as one chip ("2–4").
type Cite = (n: number | number[], key: string) => ReactNode;

const OPEN = "\uE000"; // written "\uE000<k>\uE004": k = index of the mark in `marks`
const OPEN_END = "\uE004";
const CLOSE = "\uE001";
const FLAG = /(\uE002[\d,:]+\uE003)/;  // \uE002<k>:<cites>\uE003, placed after a mark and its citations

export type Flag = (k: number, cites: number[], key: string) => ReactNode;
/** Renders an underlined mark (k = index in `marks`) as an element of its own (0.9.18: the mark
 * opens its finding, no ⚠ after it). */
export type MarkRender = (k: number, children: ReactNode, key: string) => ReactNode;
let markRender: MarkRender | null = null;
const MARKERS = /\uE000\d*\uE004|\uE001|\uE002[^\uE003]*\uE003/g; // every marker this file inserts

/** Text with highlight markers -> nodes; `state.open` carries a highlight across bold or code. */
// Source labels in a chat answer (customer names, the General Knowledge Base): shown in italics, so
// they read as names of where a fact comes from, not as facts. Set for the render of one answer.
let labelRx: RegExp | null = null;

function labelled(text: string, key: string): ReactNode[] {
  if (!labelRx || !text) return [text];
  const out: ReactNode[] = [];
  let last = 0;
  for (const m of text.matchAll(labelRx)) {
    if (m.index! > last) out.push(text.slice(last, m.index));
    out.push(<em key={`${key}n${m.index}`} className="source-name">{m[0]}</em>);
    last = m.index! + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function labelPattern(names: string[]): RegExp | null {
  const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const all = [...new Set([...names, "General Knowledge Base", "Knowledge Base generale", "Knowledge Base"])].filter(Boolean);
  const alts = all.sort((a, b) => b.length - a.length).map(esc);
  // "Customer #2" written translated ("Cliente #2"): the number after "#" identifies it.
  for (const n of all) { const m = /^\S+\s+(#\d+)$/.exec(n); if (m) alts.push(`[\\p{L}]+\\s+${esc(m[1])}`); }
  return alts.length ? new RegExp(`(?<![\\p{L}\\d#])(?:${alts.join("|")})(?![\\p{L}\\d])`, "giu") : null;
}

type State = { open: boolean; k?: number; flag?: Flag };
const markEl = (state: State, children: ReactNode, key: string): ReactNode =>
  markRender && state.k !== undefined ? markRender(state.k, children, key) : <mark key={key} className="check-mark">{children}</mark>;

function marked(text: string, key: string, state: State): ReactNode[] {
  if (FLAG.test(text)) {
    return text.split(FLAG).flatMap((part, i) => {
      if (!FLAG.test(part)) return part ? marked(part, `${key}f${i}`, state) : [];
      const [k, cites] = part.slice(1, -1).split(":");
      return state.flag ? [state.flag(Number(k), cites ? cites.split(",").map(Number) : [], `${key}g${i}`)] : [];
    });
  }
  if (!text.includes(OPEN) && !text.includes(CLOSE)) return [state.open ? markEl(state, labelled(text, key), key) : <span key={key}>{labelled(text, key)}</span>];
  const out: ReactNode[] = [];
  text.split(/(\uE000\d*\uE004|\uE001)/).forEach((part, i) => {
    if (part.startsWith(OPEN)) { state.open = true; state.k = Number(part.slice(1, -1)); }
    else if (part === CLOSE) state.open = false;
    else if (part) out.push(state.open ? markEl(state, labelled(part, `${key}m${i}`), `${key}m${i}`) : <span key={`${key}p${i}`}>{labelled(part, `${key}p${i}`)}</span>);
  });
  return out;
}

const PRIVATE = /[\uE000-\uE004]/g; // our marker characters: never taken from the text itself

/** Spans where a mark must not go: fenced code blocks (shown raw), [text](url) links (the URL
 * must stay intact, and a flag button must not sit inside a link), citation markers ("[12]" must
 * stay a citation) and flag tokens already placed. */
function protectedRanges(s: string): [number, number][] {
  const out: [number, number][] = [];
  const fence = /^```[^\n]*\n[\s\S]*?(?:^```[^\n]*$|(?![\s\S]))/gm;
  for (const m of s.matchAll(fence)) out.push([m.index ?? 0, (m.index ?? 0) + m[0].length]);
  for (const re of [/\[[^\]\n]{1,300}\]\([^\s)]{1,1000}\)/g, /\[\d{1,3}\]/g, /\uE002[^\uE003]*\uE003/g, /\uE000\d*\uE004/g]) {
    for (const m of s.matchAll(re)) out.push([m.index ?? 0, (m.index ?? 0) + m[0].length]);
  }
  return out;
}

/** A mark: the text to underline and, for a value, the statement it belongs to (the same value
 * may appear elsewhere in the answer, correct). */
export type Mark = { text: string; within?: string; spans?: [number, number][] };

const WORD = /[\p{L}\p{N}]/u;

/** Whether s[at, at+len) starts and ends on word edges ("5 minutes" is not inside "15 minutes"). */
function onEdges(s: string, at: number, len: number): boolean {
  const m = s.slice(at, at + len);
  const before = at > 0 ? s[at - 1] : "";
  const after = s[at + len] ?? "";
  // "5 hours" is not inside "1.5 hours" or "2,5 ore": a digit, a point or comma, then the mark's digit.
  const decimal = /\d/.test(m[0]) && /[.,]/.test(before) && at > 1 && /\d/.test(s[at - 2]);
  return !decimal && !(WORD.test(m[0]) && before && WORD.test(before)) && !(WORD.test(m[m.length - 1]) && after && WORD.test(after));
}

/** The first occurrence of `m` outside protected spans and on word edges, from `from` to `to`, or -1. */
function findFree(s: string, m: string, from = 0, to = s.length): number {
  const ranges = protectedRanges(s);
  for (let at = s.indexOf(m, from); at >= 0 && at + m.length <= to; at = s.indexOf(m, at + 1)) {
    if (!ranges.some(([a, b]) => at < b && at + m.length > a) && onEdges(s, at, m.length)) return at;
  }
  return -1;
}

const balanced = (s: string, at: number) => s.slice(0, at).split(OPEN).length === s.slice(0, at).split(CLOSE).length;

/** Insert highlight markers around the first free occurrence of each mark (longest first), then a
 * flag token after the citations that follow it, or that follow its statement for a value
 * ("text [2]" -> "OPEN text CLOSE [2] FLAG"). */
function withMarks(source: string, marks: Mark[], spans = true): string {
  // Positions are those of the text as stored: with characters of our marker range in it (an icon
  // font of a PDF), already removed by the caller, they no longer match and the marks are searched.
  if (!spans) marks = marks.map(({ spans: _, ...m }) => m);
  let s = withSpans(source, marks);
  const order = marks.map((m, k) => ({ text: m.text.replace(PRIVATE, ""), within: m.within?.replace(PRIVATE, ""), k, placed: !!m.spans?.length }))
    .filter((m) => !m.placed) // placed at their spans by withSpans
    // One character is marked only inside its statement ("6" in "locked after 6 attempts"), on word edges.
    .filter((m) => m.text && (m.text.trim().length > 1 || (!!m.within && /^[\p{L}\p{N}]$/u.test(m.text.trim()))))
    .sort((a, b) => b.text.length - a.text.length);
  const seen = new Set<string>();
  for (const { text: m, within, k } of order) {
    const id = `${m}\u0000${within ?? ""}`;
    if (seen.has(id)) continue;
    seen.add(id);
    let at = -1;
    let stmtEnd = -1;
    let len = m.length;
    if (within && within.trim().length > 1) {
      // The statement first (markers already placed in it are skipped by comparing without them).
      const plain = s.replace(MARKERS, "");
      // The check joins the lines of a paragraph or a ">" note with a space: match any line break
      // (and the "> " of note lines) where the statement has a space.
      const esc = (w: string) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const found = new RegExp(within.split(/\s+/).map(esc).join("(?:[ \\t]+|[ \\t]*\\n>?[ \\t]*)")).exec(plain);
      const sAt = found ? found.index : -1;
      const sLen = found ? found[0].length : 0;
      if (sAt >= 0) {
        // Map the statement's span back to `s` (which may hold markers).
        let i = 0, j = 0, start = -1, end = -1;
        while (i <= s.length) {
          if (j === sAt && start < 0) start = i;
          if (j === sAt + sLen) { end = i; break; }
          if (i === s.length) break;
          const c = s[i];
          if (c === OPEN) { i = s.indexOf(OPEN_END, i) + 1; continue; }
          if (c === CLOSE) { i++; continue; }
          if (c === "\uE002") { i = s.indexOf("\uE003", i) + 1; continue; }
          i++; j++;
        }
        if (start >= 0 && end >= 0) {
          at = findFree(s, m, start, end);
          stmtEnd = end;
          if (at < 0 && m === within && !s.slice(start, end).includes("```")) {
            // The whole statement, written over several lines (a ">" note): marked as it is written.
            at = start;
            len = end - start;
          }
        }
      }
    }
    // A value whose statement was found but cannot be marked there (inside a code block, shown as
    // written) is listed under the answer: never marked on another, correct occurrence.
    if (at < 0 && stmtEnd < 0) at = findFree(s, m);
    if (at < 0 || !balanced(s, at)) continue; // not found, or inside another
    if (s.slice(at, at + len).includes(OPEN) || s.slice(at, at + len).includes(CLOSE)) continue;
    const end = at + len;
    const span = s.slice(at, end);
    // In a table row the flag stays in the value's cell: after the row's closing "|" the line would
    // no longer be a table row and the table would break.
    const lineStart = s.lastIndexOf("\n", at) + 1;
    const lineEnd = s.indexOf("\n", at) < 0 ? s.length : s.indexOf("\n", at);
    const inRow = isTableRow(s.slice(lineStart, lineEnd).replace(MARKERS, ""));
    const after = !inRow && stmtEnd > end && balanced(s, stmtEnd) ? stmtEnd : end;
    const tail = /^(?:\*\*|\*|`)?((?:[ \t]*\[\d{1,3}\])*)/.exec(s.slice(after))!; // after a closing **, * or `; same line only
    const cites = [...tail[1].matchAll(/\d{1,3}/g)].map((x) => x[0]).join(",");
    const open = `${OPEN}${k}${OPEN_END}`;
    const flagAt = after + tail[0].length + open.length + 1; // OPEN<k> and CLOSE are inserted before it
    s = s.slice(0, at) + open + span + CLOSE + s.slice(end);
    s = s.slice(0, flagAt) + `\uE002${k}:${cites}\uE003` + s.slice(flagAt);
  }
  return s;
}

/** Marks whose place the server gives (0.10.0): character ranges of the source, set from the answer's
 * blocks, so nothing is searched. A range already taken by a shorter, more precise mark (a value inside
 * its statement) is left out of the longer one, which keeps the rest; each mark gets its flag token
 * after its last piece (for placedMarks and its citations). */
function withSpans(source: string, marks: Mark[]): string {
  const ins: { at: number; text: string; open: boolean }[] = [];
  const taken: [number, number][] = [];
  const order = marks.map((m, k) => ({ m, k })).filter(({ m }) => m.spans?.length)
    .sort((x, y) => x.m.spans!.reduce((n, [a, b]) => n + b - a, 0) - y.m.spans!.reduce((n, [a, b]) => n + b - a, 0));
  for (const { m, k } of order) {
    let pieces: [number, number][] = [];
    for (const [a, b] of m.spans!) {
      if (!(0 <= a && a < b && b <= source.length)) continue;
      let rest: [number, number][] = [[a, b]];
      for (const [ta, tb] of taken) rest = rest.flatMap(([x, y]) => (tb <= x || ta >= y ? [[x, y]] : [[x, ta], [tb, y]].filter(([p, q]) => q > p)) as [number, number][]);
      pieces = pieces.concat(rest.filter(([x, y]) => source.slice(x, y).trim()));
    }
    if (!pieces.length) continue;
    pieces.sort((x, y) => x[0] - y[0]);
    pieces.forEach(([a, b], i) => {
      ins.push({ at: a, text: `${OPEN}${k}${OPEN_END}`, open: true });
      ins.push({ at: b, text: CLOSE + (i === pieces.length - 1 ? `\uE002${k}:\uE003` : ""), open: false });
      taken.push([a, b]);
    });
  }
  // From the end, so earlier positions do not move; at one position the closing goes before the opening.
  ins.sort((x, y) => y.at - x.at || (x.open === y.open ? 0 : x.open ? -1 : 1));
  let s = source;
  for (const { at, text } of ins) s = s.slice(0, at) + text + s.slice(at);
  return s;
}

/** Where each mark was placed (true) or not found in the text (false). */
export function placedMarks(source: string, marks: Mark[]): boolean[] {
  const s = withMarks(source.replace(PRIVATE, ""), marks, source.search(PRIVATE) < 0);
  return marks.map((_, k) => s.includes(`\uE002${k}:`));
}

const LINK = /^\[([^\]\n]{1,300})\]\((https?:\/\/[^\s)]{1,1000})\)$/;

function inline(text: string, cite?: Cite, links?: Set<string>, flag?: Flag,
                state: State = { open: false, flag }, prefix = ""): ReactNode[] {
  const out: ReactNode[] = [];
  const link = "\\[[^\\]\\n]{1,300}\\]\\(https?:\\/\\/[^\\s)]{1,1000}\\)|";
  // Citations side by side become one token "[2,3,4]" (one chip): a row of numbers reads as noise.
  if (cite) text = text.replace(/\[\d{1,3}\](?:\s*\[\d{1,3}\])+/g, (run) => `[${[...run.matchAll(/\d{1,3}/g)].map((x) => x[0]).join(",")}]`);
  const re = new RegExp(`(${links ? link : ""}\\*\\*[^*]+\\*\\*|\`[^\`]+\`|\\*[^*\\s][^*]*\\*${cite ? "|\\[\\d{1,3}(?:,\\d{1,3})*\\]" : ""})`, "g");
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(...marked(text.slice(last, m.index), `${prefix}t${last}`, state));
    const tok = m[0];
    const k = `${prefix}${m.index}`;
    const l = links && tok.startsWith("[") ? LINK.exec(tok) : null;
    if (l) {
      out.push(links!.has(l[2])
        ? <a key={k} href={l[2]} target="_blank" rel="noopener noreferrer nofollow" className="record-inline-link">{marked(l[1], k, state)}</a>
        : <span key={k}>{marked(l[1], k, state)}</span>);
    } else if (tok.startsWith("**")) out.push(<strong key={k}>{inline(tok.slice(2, -2), cite, links, flag, state, `${k}.`)}</strong>); // [n] inside bold stays a citation
    else if (tok.startsWith("`")) out.push(<code key={k}>{marked(tok.slice(1, -1), k, state)}</code>);
    else if (tok.startsWith("[") && cite) {
      const nums = tok.slice(1, -1).split(",").map(Number);
      out.push(cite(nums.length === 1 ? nums[0] : nums, k));
    }
    else out.push(<em key={k}>{inline(tok.slice(1, -1), cite, links, flag, state, `${k}.`)}</em>);
    last = m.index + tok.length;
  }
  if (last < text.length) out.push(...marked(text.slice(last), `${prefix}t${last}`, state));
  return out;
}

const isListItem = (l: string) => /^\s*(-|\d+\.)\s+/.test(l);
const isTableRow = (l: string) => /^\s*\|.*\|\s*$/.test(l);
const cells = (l: string) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());

// The citations closing a line ("... timestamp [1]." -> {1}), before an answer-check flag and the final stop.
const TRAILING = /((?:\s*\[\d{1,3}\])+)(\s*(?:\uE002[\d,:]+\uE003)?\s*[.;:!?]?\s*)$/;
const citesOf = (text: string) => new Set([...text.matchAll(/\[(\d{1,3})\]/g)].map((x) => Number(x[1])));
const sameSet = (a: Set<number>, b: Set<number>) => a.size === b.size && [...a].every((n) => b.has(n));

/** Items that each end with the same citations: shown once, not on every line. A run of items
 *  citing the same passages keeps them on its last item only; when every item cites what the
 *  heading or lead line above already cites, the items show none. */
export function oneCitePerRun(items: string[], lead?: Set<number>): string[] {
  const ends = items.map((t) => { const m = TRAILING.exec(t); return m ? citesOf(m[1]) : null; });
  const out = [...items];
  const strip = (i: number) => { out[i] = out[i].replace(TRAILING, "$2"); };
  if (ends.length > 1 && ends.every((e) => e && ends[0] && sameSet(e, ends[0])) && lead && [...ends[0]!].every((n) => lead.has(n))) {
    ends.forEach((_, i) => strip(i));
    return out;
  }
  for (let i = 0; i < ends.length - 1; i++) {
    const e = ends[i], next = ends[i + 1];
    if (e && next && sameSet(e, next)) strip(i);
  }
  return out;
}

function list(lines: string[], key: number, cite?: Cite, links?: Set<string>, flag?: Flag, lead?: Set<number>): ReactNode {
  const first = /^(\d+)\./.exec(lines[0].trim());
  const ordered = first !== null;
  const items: { text: string; children: string[] }[] = [];
  for (const l of lines) {
    if (/^ {4}/.test(l) && items.length) items[items.length - 1].children.push(l.slice(4));
    else items.push({ text: l.replace(/^\s*(-|\d+\.)\s+/, ""), children: [] });
  }
  if (cite) oneCitePerRun(items.map((it) => it.text), lead).forEach((t, i) => { items[i].text = t; });
  const body = items.map((it, i) => (
    <li key={i}>{inline(it.text, cite, links, flag)}{it.children.length > 0 && list(it.children, i, cite, links, flag, citesOf(it.text))}</li>
  ));
  // A list cut by a code block goes on from its number ("3." after the command of step 2).
  const start = first ? Number(first[1]) : 1;
  return ordered ? <ol key={key} start={start > 1 ? start : undefined}>{body}</ol> : <ul key={key}>{body}</ul>;
}

// `breaks`: keep single line breaks inside paragraphs (extracted document text, OCR lines).
/** `tables`: answers only (0.11.3): each table gets a Download CSV button, files named from it. */
export function Markdown({ source, breaks = false, cite, marks, links, flag, mark, names, tables }: { source: string; breaks?: boolean; cite?: Cite; marks?: Mark[]; links?: Set<string>; flag?: Flag; mark?: MarkRender; names?: string[]; tables?: TableFiles }) {
  labelRx = names ? labelPattern(names) : null;
  markRender = mark ?? null;
  tableFiles = tables ?? null;
  try {
    return render(source, breaks, cite, marks, links, flag);
  } finally {
    labelRx = null;
    markRender = null;
    tableFiles = null;
  }
}

export interface TableFiles { label: string; when: Date }
let tableFiles: TableFiles | null = null;

function tableBlock(rows: string[][], key: number, index: number, table: ReactNode): ReactNode {
  if (!tableFiles) return <div className="table-wrap" key={key}>{table}</div>;
  const name = csvFileName(tableFiles.label, tableFiles.when, index);
  return (
    <div className="table-tools" key={key}>
      <button type="button" className="table-dl" aria-label="Download CSV" title="Download CSV" onClick={() => downloadCsv(name, rows)}>
        <Icon name="download" size={15} />
      </button>
      <div className="table-wrap">{table}</div>
    </div>
  );
}

function render(source: string, breaks: boolean, cite?: Cite, marks?: Mark[], links?: Set<string>, flag?: Flag) {
  const clean = source.replace(PRIVATE, ""); // e.g. icon-font characters from a PDF: plain text, not markers
  const lines = (marks?.length ? withMarks(clean, marks, clean.length === source.length) : clean).replace(/\r/g, "").split("\n");
  const blocks: ReactNode[] = [];
  let i = 0;
  let tablesSeen = 0;
  let lead: Set<number> | undefined; // citations of the heading or lead line right above a list
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    const above = lead;
    lead = undefined;

    if (line.startsWith("```")) {
      const code: string[] = [];
      i++;
      while (i < lines.length && !lines[i].startsWith("```")) code.push(lines[i++]);
      i++;
      blocks.push(<pre key={i}><code>{code.join("\n")}</code></pre>);
      continue;
    }
    const h = /^(#{1,3})\s+(.*)$/.exec(line);
    if (h) {
      const Tag = (["h1", "h2", "h3"] as const)[h[1].length - 1];
      blocks.push(<Tag key={i}>{inline(h[2], cite, links, flag)}</Tag>);
      lead = citesOf(h[2]);
      i++;
      continue;
    }
    if (line.startsWith(">")) {
      const note: string[] = [];
      while (i < lines.length && lines[i].startsWith(">")) note.push(lines[i++].replace(/^>\s?/, ""));
      blocks.push(<div className="notice" key={i}>{inline(note.join(" "), cite, links, flag)}</div>);
      continue;
    }
    if (isTableRow(line)) {
      const rows: string[][] = [];
      while (i < lines.length && isTableRow(lines[i])) {
        if (!/^\s*\|[\s\-:|]+\|\s*$/.test(lines[i])) rows.push(cells(lines[i]));
        i++;
      }
      if (!rows.length) continue; // only separator rows: nothing to show
      const [head, ...body] = rows;
      blocks.push(tableBlock(rows, i, tablesSeen++, (
        <table style={{ minWidth: 0 }}>
          <thead><tr>{head.map((c, j) => <th key={j}>{inline(c, cite, links, flag)}</th>)}</tr></thead>
          <tbody>{body.map((r, k) => <tr key={k}>{r.map((c, j) => <td key={j} style={{ height: "auto" }}>{inline(c, cite, links, flag)}</td>)}</tr>)}</tbody>
        </table>
      )));
      continue;
    }
    if (isListItem(line)) {
      const items: string[] = [];
      while (i < lines.length && (isListItem(lines[i]) || /^ {4}\S/.test(lines[i]))) items.push(lines[i++]);
      blocks.push(list(items, i, cite, links, flag, above));
      continue;
    }
    // The first line always belongs to the paragraph: "#tag" or "| a" match no block above and
    // would otherwise never be consumed (endless loop, frozen tab).
    const para: string[] = [lines[i++]];
    while (i < lines.length && lines[i].trim() && !/^(#|>|```|\s*\||\s*(-|\d+\.)\s)/.test(lines[i])) para.push(lines[i++]);
    lead = citesOf(para.join(" "));
    blocks.push(
      <p key={i}>
        {breaks ? para.flatMap((l, j) => (j ? [<br key={`b${j}`} />, ...inline(l, cite, links, flag)] : inline(l, cite, links, flag))) : inline(para.join(" "), cite, links, flag)}
      </p>,
    );
  }
  return <div className="prose">{blocks}</div>;
}
