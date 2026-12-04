// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";
import { guardedHref, guardLeave, setLeaveGuard } from "./leaveGuard";

describe("leave guard (0.9.1)", () => {
  it("goes on at once when nothing is unsaved, asks first when something is", () => {
    const proceed = vi.fn();
    guardLeave(proceed);
    expect(proceed).toHaveBeenCalledTimes(1);
    let dirty = true;
    const asked: (() => void)[] = [];
    const off = setLeaveGuard({ dirty: () => dirty, ask: (p) => asked.push(p) });
    guardLeave(proceed);
    expect(proceed).toHaveBeenCalledTimes(1);
    asked[0]();                       // the person agrees
    expect(proceed).toHaveBeenCalledTimes(2);
    dirty = false;
    guardLeave(proceed);
    expect(proceed).toHaveBeenCalledTimes(3);
    off();
  });
  it("stops in-app links only, never new tabs, downloads or other sites", () => {
    const off = setLeaveGuard({ dirty: () => true, ask: () => undefined });
    document.body.innerHTML = '<a id="in" href="/chat">x</a><a id="out" href="https://example.com/">y</a><a id="tab" href="/chat" target="_blank">z</a><a id="dl" href="/f" download>d</a>';
    const click = (id: string, init: MouseEventInit = {}) => {
      const e = new MouseEvent("click", { bubbles: true, button: 0, ...init });
      Object.defineProperty(e, "target", { value: document.getElementById(id) });
      return guardedHref(e);
    };
    expect(click("in")).toBe("/chat");
    expect(click("out")).toBeNull();
    expect(click("tab")).toBeNull();
    expect(click("dl")).toBeNull();
    expect(click("in", { ctrlKey: true })).toBeNull();
    off();
    expect(click("in")).toBeNull();     // no guard: nothing is stopped
  });
});

// 0.9.1 lab test: the customer selector changed the customer through a guarded call but moved the
// page right after, unguarded, so the editor closed without asking. The whole move is guarded.
describe("customer selector", () => {
  it("guards the whole move, customer and page", async () => {
    const { readFileSync } = await import("node:fs");
    const app = readFileSync(`${process.cwd()}/src/App.tsx`, "utf8");  // jsdom file: no file:// import.meta.url
    expect(app).toMatch(/onSelect=\{\(id\) => guardLeave\(\(\) => \{\s*select\(id\);[\s\S]{0,400}?navigate\(/);
  });
});
