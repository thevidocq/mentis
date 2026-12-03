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

// The customer named at the top of an answer was hard to see (12 px, muted): it now has the accent.
describe("answer scope", () => {
  const css = readFileSync(new URL("./chat.css", import.meta.url), "utf8");
  const view = readFileSync(new URL("./MessageView.tsx", import.meta.url), "utf8");
  it("is a rounded label on the tint of the source numbers, one per customer, with a dash between", () => {
    expect(view).toMatch(/className="answer-scope"/);
    expect(view).toMatch(/answer-scope-sep[^>]*>–</);
    expect(view).not.toMatch(/answer-dot/);
    expect(css).toMatch(/^\.answer-scope \{[^}]*border-radius: 999px[^}]*color-mix\(in srgb, var\(--accent-text\) 14%, transparent\)/m);
  });
});

// 0.8.5: more room to write, a smaller fold button with its chevron at the exact centre, the model in italics.
describe("chat details", () => {
  const css = readFileSync(new URL("./chat.css", import.meta.url), "utf8");
  const page = readFileSync(new URL("./ChatPage.tsx", import.meta.url), "utf8");
  it("the question box is 20 px taller than before 0.8.5", () => {
    expect(css).toMatch(/\.composer textarea \{[^}]*min-height: 44px/);
  });
  it("the fold button is 18 px with a 10 px chevron: (18 - 2 border - 10) / 2 = 3 px on every side", () => {
    expect(css).toMatch(/^\.sidebar-fold \{[^}]*width: 18px; height: 18px;[^}]*box-sizing: border-box/m);
    expect(css).toMatch(/border: 1px solid var\(--border\)/);
    expect(css).toMatch(/display: grid; place-items: center/);
    expect(page).toMatch(/chevronRight" : "chevronLeft"\} size=\{10\}/);
  });
  it("the answering model is in italics", () => {
    expect(css).toMatch(/^\.answer-model \{[^}]*font-style: italic/m);
  });
});

// A thumbs down was shown in the accent green, like a thumbs up: it is red.
describe("feedback", () => {
  const css = readFileSync(new URL("./chat.css", import.meta.url), "utf8");
  const view = readFileSync(new URL("./MessageView.tsx", import.meta.url), "utf8");
  it("shows a chosen thumbs down in red", () => {
    expect(view).toMatch(/icon-btn fb-down/);
    expect(css).toMatch(/\.icon-btn\.fb-down\.on \{[^}]*color: var\(--danger\)/);
  });
});

// The answers were 64 px narrower than the question box (the thread's padding was inside its 860 px).
describe("column", () => {
  const css = readFileSync(new URL("./chat.css", import.meta.url), "utf8");
  it("answers and the question box share one width", () => {
    expect(css).toMatch(/\.chat-shell \{ --chat-col: 860px; \}/);
    expect(css).toMatch(/\.chat-thread \{ max-width: calc\(var\(--chat-col\) \+ 64px\);[^}]*padding: 24px 32px 12px/);
    expect(css).toMatch(/\.composer-wrap \{[^}]*max-width: var\(--chat-col\)/);
    expect(css).toMatch(/\.chat-bottom \{ padding: 8px calc\(32px \+ var\(--gutter, 0px\)\) 14px 32px;/);
  });
  // 0.8.7: the conversation's scrollbar (right side only) moved the answers 5 px left of the question box.
  it("the box reserves the conversation's scrollbar width, so both stay centred on one axis", () => {
    expect(css).toMatch(/\.chat-scroll \{[^}]*scrollbar-gutter: stable/);
    expect(css).toMatch(/\.chat-bottom \{ padding: 6px calc\(10px \+ var\(--gutter, 0px\)\)/);
    const page = readFileSync(new URL("./ChatPage.tsx", import.meta.url), "utf8");
    expect(page).toMatch(/setGutter\(el\.offsetWidth - el\.clientWidth\)/);
    expect(page).toMatch(/className="chat-bottom" style=\{\{ "--gutter"/);
  });
});
