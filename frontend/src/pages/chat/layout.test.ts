import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

// On a 1440 px screen, opening Sources moved the panel below the chat (the base ".shell" wraps its
// children, and it was loaded after the chat's rule): the window then showed only the panel.
describe("chat layout", () => {
  const css = readFileSync(new URL("./chat.css", import.meta.url), "utf8");
  it("keeps list, chat and sources on one row whatever the stylesheet order", () => {
    expect(css).toMatch(/^\.shell\.chat-shell \{[^}]*flex-wrap: nowrap/m);
  });
  it("lets the conversation shrink when the sources open", () => {
    expect(css).toMatch(/^\.chat-main \{[^}]*min-width: 0/m);
  });
});
