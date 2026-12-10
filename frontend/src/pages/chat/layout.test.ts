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
  it("is a rounded label on the tint of the source numbers, one per customer, with a small dot between", () => {
    expect(view).toMatch(/className="answer-scope"/);
    expect(view).toMatch(/className="answer-scope-sep" aria-hidden="true" \/>/);
    expect(css).toMatch(/^\.answer-scope-sep \{[^}]*width: 4px; height: 4px; border-radius: 50%/m);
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
  it("the fold button is 26 px with a 14 px chevron: (26 - 2 border - 14) / 2 = 5 px on every side (0.8.7)", () => {
    expect(css).toMatch(/^\.sidebar-fold \{[^}]*width: 26px; height: 26px;[^}]*box-sizing: border-box/m);
    expect(css).toMatch(/^\.sidebar-fold \{[^}]*padding: 0;[^}]*line-height: 0/m);
    expect(css).toMatch(/display: grid; place-items: center/);
    expect(css).toMatch(/\.sidebar-fold svg \{ display: block; \}/);
    expect(page).toMatch(/chevronRight" : "chevronLeft"\} size=\{14\}/);
  });
  it("the fold button sits 5 px outside the sidebar, so the list's scrollbar stays on the edge (0.8.7)", () => {
    expect(css).toMatch(/^\.sidebar-fold \{[^}]*left: calc\(var\(--sidebar-w\) \+ 5px\)/m);
    expect(css).toMatch(/\.chat-history \{ margin-right: 0; \}/);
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
  it("the thumbs have no background, chosen or hovered (0.11.2)", () => {
    expect(css).toMatch(/\.answer-foot \.icon-btn, \.answer-foot \.icon-btn:hover, \.answer-foot \.icon-btn\.on \{ background: transparent; \}/);
    expect(css).not.toMatch(/\.answer-foot[^{]*\{[^}]*background: (var\(--accent-soft\)|color-mix)/);
  });
});

// The answers were 64 px narrower than the question box (the thread's padding was inside its 860 px).
describe("column", () => {
  const css = readFileSync(new URL("./chat.css", import.meta.url), "utf8");
  it("answers and the question box share one width", () => {
    expect(css).toMatch(/\.chat-shell \{ --chat-col: 960px; \}/); // 910 px before 0.11.2, 860 px before 0.9.11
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
