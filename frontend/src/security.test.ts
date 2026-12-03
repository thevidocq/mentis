import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const read = (p: string) => readFileSync(new URL(p, import.meta.url), "utf8");

// 0.9.3 security pass.
describe("Content-Security-Policy", () => {
  it("the preview the end-to-end tests use serves the production headers, from the one nginx file", () => {
    const vite = read("../vite.config.ts");
    expect(vite).toMatch(/readFileSync\(new URL\("\.\/security-headers\.conf"/);
    expect(vite).toMatch(/preview: \{ proxy: .*, headers: securityHeaders \}/);
    const conf = read("../security-headers.conf");
    expect(conf).toMatch(/style-src 'self';/);
    expect(conf).toMatch(/script-src 'self';/);
    expect(conf).not.toMatch(/unsafe-inline|unsafe-eval/);
  });
  it("the editor injects no <style> element (blocked by style-src 'self'); its rules are in write.css", () => {
    expect(read("./pages/documents/write/MarkdownEditor.tsx")).toMatch(/injectCSS: false/);
    expect(read("./pages/documents/write/write.css")).toMatch(/^\.ProseMirror \{ position: relative;/m);
  });
});
