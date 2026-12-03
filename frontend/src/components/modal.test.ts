import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

// A tall modal (a customer's LLM settings) grew past the window: its title, Close button and
// footer were cut off and could not be reached. The body scrolls instead.
describe("modal layout", () => {
  const css = readFileSync(new URL("../styles/base.css", import.meta.url), "utf8");
  const rule = (sel: string) => css.match(new RegExp(`^\\${sel} \\{([^}]*)\\}`, "m"))?.[1] ?? "";
  it("never grows past the window", () => {
    expect(rule(".modal")).toMatch(/max-height: calc\(100dvh - 48px\)/);
    expect(rule(".modal")).toMatch(/flex-direction: column/);
  });
  it("scrolls its body", () => {
    expect(rule(".modal-body")).toMatch(/overflow-y: auto/);
    expect(rule(".modal-body")).toMatch(/min-height: 0/);
  });
});

// Card and window titles stand apart from their content (0.8.2): the theme's raised tone, and the
// hover of their buttons one step further so it still shows.
describe("card and window titles", () => {
  const css = readFileSync(new URL("../styles/base.css", import.meta.url), "utf8");
  it("use the raised tone", () => {
    expect(css).toMatch(/^\.card-head \{[^}]*background: var\(--raised\)/m);
    expect(css).toMatch(/^\.modal-head \{[^}]*background: var\(--raised\)/m);
  });
  it("keep a visible hover on their buttons", () => {
    expect(css).toMatch(/\.card-head \.btn:hover[^{]*\{[^}]*color-mix\(in srgb, var\(--raised\), var\(--text\) 10%\)/);
  });
});
