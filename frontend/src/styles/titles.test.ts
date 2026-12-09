import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

// Every titled box looks the same (0.8.2–0.8.3): card titles, window titles, table headers and the
// document overview panels sit on the theme's raised tone, at the same height (44 px in 0.8.5, 40 px since 0.8.6).
const src = new URL("..", import.meta.url).pathname;
const read = (p: string) => readFileSync(join(src, p), "utf8");
function files(dir: string): string[] {
  return readdirSync(join(src, dir)).flatMap((f) => {
    const p = join(dir, f);
    return statSync(join(src, p)).isDirectory() ? files(p) : p.endsWith(".tsx") ? [p] : [];
  });
}

describe("titles", () => {
  const base = read("styles/base.css");
  it("table headers have the raised tone and the height of card titles", () => {
    expect(base).toMatch(/^th \{[^}]*background: var\(--raised\)[^}]*height: 40px/m);
    expect(base).toMatch(/^\.card-head \{[^}]*min-height: 40px/m);
  });
  it("the documents overview has no panels since 0.9.6, and its bar has the sidebar's tone", () => {
    const docs = read("pages/documents/documents.css");
    expect(docs).not.toMatch(/^\.ov-ph \{/m);
    expect(docs).toMatch(/^\.docs-bar \{[^}]*background: var\(--surface\)/m);
  });
  it("every card with content has a title", () => {
    // Stat tiles (cards with their own padding) have no title by design.
    const missing: string[] = [];
    for (const f of files("pages")) {
      const lines = read(f).split("\n");
      lines.forEach((l, i) => {
        if (/className="card"/.test(l) && !/style=\{\{[^}]*padding/.test(l) && !/card-head/.test(l + lines[i + 1])) missing.push(`${f}:${i + 1}`);
      });
    }
    expect(missing).toEqual([]);
  });
  it("the users and the invitations tables share their columns", () => {
    const users = read("pages/Users.tsx");
    const cols = users.match(/<colgroup>.*?<\/colgroup>/g) ?? [];
    expect(cols.length).toBe(2);
    expect(cols[0]).toBe(cols[1]);
  });
  it("the scrollbar thumb runs on a visible track (0.8.6)", () => {
    const base = read("styles/base.css");
    expect(base).toMatch(/scrollbar-color: var\(--muted\) var\(--raised\)/);
    expect(base).toMatch(/::-webkit-scrollbar-track \{[^}]*background: var\(--raised\)/);
    expect(base).toMatch(/::-webkit-scrollbar-thumb \{[^}]*background: var\(--muted\)/);
  });
  it("the document's controls share one compact size, 32 px (0.8.7)", () => {
    const docs = read("pages/documents/documents.css");
    // select.input: a plain "select" rule loses to base.css's 40 px ".input, select.input".
    expect(docs).toMatch(/^\.doc-link-field select\.input \{ height: 32px;/m);
    expect(docs).toMatch(/^\.doc-link \.btn, \.doc-actions \.btn \{ height: 32px;/m);
    expect(docs).toMatch(/^\.doc-actions \.icon-btn \{ width: 32px; height: 32px; \}/m);
  });
  it("a question has its own raised tone, apart from the answer (0.8.7)", () => {
    const chat = read("pages/chat/chat.css");
    expect(chat).toMatch(/^\.msg-user \.bubble \{[^}]*background: var\(--raised\)/m);
    expect(chat).not.toMatch(/\[data-theme="light"\] \.msg-user \.bubble \{ background/);
  });
  it("the documents page is one surface: one bar, one background, the list as a table (0.9.5)", () => {
    const docs = read("pages/documents/documents.css");
    expect(docs).toMatch(/^\.docs-page \{[^}]*background: var\(--bg\)/m);
    expect(docs).toMatch(/^\.docs-bar \{/m);
    // the list's columns are fixed by the table, not by its content (0.9.1's fixed width, kept)
    expect(docs).toMatch(/^\.doc-item \{ display: grid; grid-template-columns: var\(--doc-cols\)/m);
    // the document's header and tabs have no tone of their own
    expect(docs).not.toMatch(/^\.doc-head \{[^}]*background/m);
    expect(docs).not.toMatch(/^\.doc-tabs \{[^}]*background/m);
  });
  it("the sidebar is 340 px, one token for administration and the chat (0.11.1)", () => {
    expect(read("styles/base.css")).toMatch(/--sidebar-w: 340px;/);
  });
  it("top and bottom bars share their height and line colour across columns (0.9.4)", () => {
    const base = read("styles/base.css"), docs = read("pages/documents/documents.css"), write = read("pages/documents/write/write.css");
    expect(base).toMatch(/--head-h: 72px; --foot-h: 64px;/);
    expect(base).toMatch(/^\.sidebar-footer \{[^}]*height: var\(--foot-h\)[^}]*border-top: 1px solid var\(--border\)/m);
    // 0.9.5: the documents page has one bar (--head-h) and no hint bar under a list column
    expect(docs).toMatch(/^\.docs-bar \{ min-height: var\(--head-h\)/m);
    expect(write).toMatch(/^\.write-pane \.doc-head \{ height: var\(--head-h\);/m);
  });
  it("a document's chips wrap before its title is cut short (0.9.1)", () => {
    const docs = read("pages/documents/documents.css");
    expect(docs).toMatch(/^\.doc-head-title \{[^}]*flex-wrap: wrap/m);
    // 0.9.2: no minimum width, or a short title pushed its chips far away; wrapping is enough.
    expect(docs).toMatch(/^\.doc-title \{[^}]*min-width: 0; max-width: 100%;/m);
  });
});
