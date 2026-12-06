// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { Composer } from "./Composer";
import type { ScopeOption } from "../../api/types";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const scopes = ["All customers", "Garda Logistica", "Iride Telecom", "Lario Tessile", "Riviera Hotels"].map(
  (name, i) => ({ id: i ? `t${i}` : null, name }) as unknown as ScopeOption);

async function mount(locked = false) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const chosen: string[] = [];
  const root = createRoot(host);
  await act(async () => root.render(
    <Composer scopes={scopes} scope={scopes[0]} locked={locked} disabled={false} onScope={(s) => chosen.push(s.name)}
      onSend={() => {}} useGeneral onUseGeneral={() => {}} integrations={[]} selected={[]} onIntegrations={() => {}} />));
  const chip = host.querySelector<HTMLButtonElement>(".scope-chip")!;
  await act(async () => chip.click());
  return { host, chosen, root };
}

function type(input: HTMLInputElement, v: string) {
  const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
  set.call(input, v);
  input.dispatchEvent(new Event("input", { bubbles: true }));
}

// 0.10.6: the customer button opens the list with a small search field, focused, that filters it.
describe("Composer customer search", () => {
  it("the button opens the list with a focused search field that filters it", async () => {
    const { host, chosen, root } = await mount();
    const input = host.querySelector<HTMLInputElement>(".scope-search input");
    expect(input).not.toBeNull();
    expect(document.activeElement).toBe(input);
    await act(async () => type(input!, "ar"));
    const names = [...host.querySelectorAll(".scope-picker button")].map((b) => b.textContent);
    expect(names).toEqual(["Garda Logistica", "Lario Tessile"]);
    await act(async () => input!.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true })));
    await act(async () => input!.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true })));
    expect(chosen).toEqual(["Lario Tessile"]);
    expect(host.querySelector(".scope-picker")).toBeNull();
    await act(async () => root.unmount());
  });

  it("Escape closes the list", async () => {
    const { host, root } = await mount();
    const input = host.querySelector<HTMLInputElement>(".scope-search input")!;
    await act(async () => input.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })));
    expect(host.querySelector(".scope-picker")).toBeNull();
    await act(async () => root.unmount());
  });

  it("a locked chat opens no list from the button", async () => {
    const { host, root } = await mount(true);
    expect(host.querySelector(".scope-search")).toBeNull();
    await act(async () => root.unmount());
  });
});
