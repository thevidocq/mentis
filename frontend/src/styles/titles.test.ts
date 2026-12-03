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
  it("document overview panels too", () => {
    expect(read("pages/documents/documents.css")).toMatch(/^\.ov-ph \{[^}]*min-height: 40px[^}]*background: var\(--raised\)/m);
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
});
