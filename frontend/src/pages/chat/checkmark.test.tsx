// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { CheckMark } from "./CheckNotes";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

// 0.10.1: the box is drawn over the page (a portal), but React still sends its clicks to the mark:
// "Open passage" must close it, not open it again over the passage.
describe("CheckMark", () => {
  it("Open passage closes the box and opens the passage", async () => {
    const host = document.createElement("div");
    document.body.appendChild(host);
    const opened: number[] = [];
    const root = createRoot(host);
    await act(async () => root.render(
      <CheckMark issue={{ level: [2], kind: "statement", text: "x", wrong_source: true, cites: [3], reason: "passage 3 does" }}
        cites={() => [3]} onPassage={(n) => opened.push(n)}>x</CheckMark>));
    await act(async () => host.querySelector("mark")!.dispatchEvent(new MouseEvent("click", { bubbles: true })));
    const open = document.querySelector<HTMLButtonElement>(".check-open");
    expect(open?.textContent).toContain("Open passage 3");
    await act(async () => open!.dispatchEvent(new MouseEvent("click", { bubbles: true })));
    expect(opened).toEqual([3]);
    expect(document.querySelector(".check-pop")).toBeNull();
    await act(async () => root.unmount());
  });
});
