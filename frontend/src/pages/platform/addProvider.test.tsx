// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it } from "vitest";
import { AddProviderMenu } from "./AddProviderMenu";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

// 0.11.3: Add provider first asks what the model is for, then opens the form for that use.
describe("Add provider", () => {
  it("offers the three uses and gives the one picked", async () => {
    const host = document.createElement("div");
    document.body.appendChild(host);
    const picked: string[] = [];
    const root = createRoot(host);
    await act(async () => root.render(<AddProviderMenu onPick={(r) => picked.push(r)} />));
    expect(host.querySelector(".use-menu")).toBeNull();
    await act(async () => host.querySelector<HTMLButtonElement>(".btn-primary")!.click());
    const items = [...host.querySelectorAll<HTMLButtonElement>(".use-item")];
    expect(items.map((b) => b.querySelector("strong")!.textContent)).toEqual(["Answers", "Answer check", "Search planning"]);
    await act(async () => items[1].click());
    expect(picked).toEqual(["checker"]);
    expect(host.querySelector(".use-menu")).toBeNull();
    await act(async () => host.querySelector<HTMLButtonElement>(".btn-primary")!.click());
    await act(async () => document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" })));
    expect(host.querySelector(".use-menu")).toBeNull();
    await act(async () => root.unmount());
  });
});
