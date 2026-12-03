/** One guard for work that is not saved (0.9.1). Whoever holds unsaved changes (the document
 * editor) registers how to ask; every way out of it — the documents list, Overview, a draft, a link
 * of the menus, the customer selector — goes through `guardLeave`, which asks first and goes on only
 * when the person agrees. Reloading or closing the tab is covered by the browser's own question
 * (beforeunload), set by the same owner. */
export interface LeaveGuard {
  dirty: () => boolean;
  ask: (proceed: () => void) => void;
}

let current: LeaveGuard | null = null;

/** Register a guard; the returned function removes it (only if it is still the one registered). */
export function setLeaveGuard(guard: LeaveGuard): () => void {
  current = guard;
  return () => { if (current === guard) current = null; };
}

/** Run `proceed` now, or after the person agrees to lose the unsaved changes. */
export function guardLeave(proceed: () => void): void {
  if (current && current.dirty()) current.ask(proceed);
  else proceed();
}

/** A click on an in-app link while changes are unsaved: the address to go to once agreed, else null.
 * New tabs (modifier keys, target=_blank), downloads and other sites are not stopped. */
export function guardedHref(e: MouseEvent): string | null {
  if (!current || !current.dirty() || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return null;
  const a = (e.target as Element | null)?.closest?.("a[href]") as HTMLAnchorElement | null;
  if (!a || (a.target && a.target !== "_self") || a.hasAttribute("download")) return null;
  const url = new URL(a.href, window.location.href);
  if (url.origin !== window.location.origin) return null;
  return url.pathname + url.search + url.hash;
}
