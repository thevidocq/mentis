/**
 * Download a table of an answer as CSV (0.11.3), in the browser: no call to the server.
 *
 * The file opens as it is in Excel set to Italian (and most European locales): semicolons between
 * fields, UTF-8 with a byte order mark, CRLF line ends. Cells are the text shown, without source
 * marks ("[3]"), check-mark tokens, links or emphasis. A cell that a spreadsheet would run as a
 * formula (=, +, -, @ at the start, unless it is a plain number) starts with an apostrophe.
 */

const MARKERS = /\d*||[^]*/g; // tokens components/Markdown inserts
const SEP = ";";
const FORMULA = /^[=+\-@\t\r]/;
const NUMBER = /^[+-]?\d+([.,]\d+)?$/;

/** The plain text of a Markdown table cell. */
export function cellText(md: string): string {
  return md
    .replace(MARKERS, "")
    .replace(/\[([^\]\n]{1,300})\]\([^\s)]{1,1000}\)/g, "$1")
    .replace(/\s*\[\d{1,3}(?:\s*,\s*\d{1,3})*\]/g, "")
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/__([^_]+)__/g, "$1")
    .replace(/(^|[^*\w])\*([^*\n]+)\*/g, "$1$2")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/<br\s*\/?>/gi, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function field(text: string): string {
  const safe = FORMULA.test(text) && !NUMBER.test(text) ? `'${text}` : text;
  return /[";\n\r]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe;
}

/** The CSV text of a table: header row first. */
export function toCsv(rows: string[][]): string {
  return "﻿" + rows.map((r) => r.map((c) => field(cellText(c))).join(SEP)).join("\r\n") + "\r\n";
}

const slug = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60) || "answer";

/** "mentis_alpina-foods_2026-12-12.csv"; a second table in the same answer gets "_2". */
export function csvFileName(label: string, when: Date, index = 0): string {
  const d = `${when.getFullYear()}-${String(when.getMonth() + 1).padStart(2, "0")}-${String(when.getDate()).padStart(2, "0")}`;
  return `mentis_${slug(label)}_${d}${index > 0 ? `_${index + 1}` : ""}.csv`;
}

export function downloadCsv(fileName: string, rows: string[][]): void {
  const url = URL.createObjectURL(new Blob([toCsv(rows)], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = fileName;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
