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
