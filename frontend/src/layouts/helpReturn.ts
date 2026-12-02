// Help opens from the account card of any page; "Back to Mentis" returns to that page (a chat, a
// document), not to the role's home page. Kept for the browser tab only (sessionStorage).

const HELP_RETURN = "mentis.help.return";

/** Where Help was opened from: "Back to Mentis" goes back there (the chat, a document), not home. */
export function rememberHelpReturn(path: string) {
  if (path.startsWith("/help")) return;
  try { sessionStorage.setItem(HELP_RETURN, path); } catch { /* storage off: Back goes home */ }
}

/** The page Help was opened from, if it is a path of this app; else null. */
export function helpReturn(): string | null {
  try {
    const p = sessionStorage.getItem(HELP_RETURN);
    return p && p.startsWith("/") && !p.startsWith("//") && !p.startsWith("/help") ? p : null;
  } catch { return null; }
}
