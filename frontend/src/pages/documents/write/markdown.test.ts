// @vitest-environment jsdom
import { Editor } from "@tiptap/core";
import { describe, expect, it } from "vitest";
import { EXTENSIONS } from "./extensions";
import { FORMS } from "./forms";

// What the editor shows is what the version holds: Markdown read by the editor and written back.
const through = (md: string) => {
  const e = new Editor({ extensions: EXTENSIONS, content: md, contentType: "markdown" } as never);
  const out = e.getMarkdown();
  e.destroy();
  return out;
};

describe("editor Markdown (0.9.0)", () => {
  it("keeps every form's outline, and writing it again changes nothing", () => {
    for (const f of FORMS.filter((x) => x.content)) {
      const once = through(f.content);
      for (const word of f.content.match(/[A-Za-z]{5,}/g) ?? []) expect(once).toContain(word);
      expect(through(once)).toBe(once); // unchanged content never makes a new version
    }
  });
  it("keeps headings, emphasis, nested lists, links, tables, code and quotes", () => {
    const md = "## Scope\n\nUnlock **the account**, *carefully*.\n\n1. One\n2. Two\n   - nested\n\n[Portal](https://portal.example.com)\n\n| Name | Phone |\n| --- | --- |\n| Mario | 085 1 |\n\n```\nGet-Process\n```\n\n> Note";
    const out = through(md);
    for (const part of ["## Scope", "**the account**", "*carefully*", "1. One", "   - nested", "[Portal](https://portal.example.com)",
      "| Mario", "Get-Process", "> Note"]) expect(out).toContain(part);
    expect(through(out)).toBe(out);
  });
  it("never makes a script or a javascript: link", () => {
    // The link is refused (isAllowedUri) and stays text; the chat and the preview link http(s) only.
    const e = new Editor({ extensions: EXTENSIONS, content: "Text <script>alert(1)</script> and [x](javascript:alert(1)).", contentType: "markdown" } as never);
    expect(e.getHTML()).not.toMatch(/<script|href="javascript:/i);
    expect(e.getMarkdown()).not.toMatch(/<script/i);
    e.destroy();
  });
});
