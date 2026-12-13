import { useEffect, useRef, useState } from "react";
import { Icon, type IconName } from "../../components/Icon";

export type Role = "answers" | "checker" | "planner";

/** The three uses of a model, in the order of the page (0.11.3). */
export const USES: { role: Role; icon: IconName; title: string; does: string }[] = [
  { role: "answers", icon: "chat", title: "Answers", does: "Writes the answers in the chat." },
  { role: "checker", icon: "shieldCheck", title: "Answer check", does: "Checks every answer against its sources." },
  { role: "planner", icon: "search", title: "Search planning", does: "Reads the passages found and searches for what is missing." },
];

/** The uses as a list of choices: in the Add provider menu, and in the form to change it. */
export function UseList({ onPick, current }: { onPick: (r: Role) => void; current?: Role }) {
  return (
    <>
      {USES.map((u) => (
        <button key={u.role} type="button" role="menuitem" className={`use-item${current === u.role ? " on" : ""}`} onClick={() => onPick(u.role)}>
          <span className="use-icon"><Icon name={u.icon} size={18} /></span>
          <span><strong>{u.title}</strong><span className="muted small">{u.does}</span></span>
        </button>
      ))}
    </>
  );
}

/** Add provider: first what the model is for, then its form (0.11.3). */
export function AddProviderMenu({ onPick }: { onPick: (r: Role) => void }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    box.current?.querySelector<HTMLButtonElement>(".use-item")?.focus();
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  return (
    <div className="add-provider" ref={box}>
      <button className="btn btn-primary" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name="plus" />Add provider<Icon name="chevronDown" size={14} />
      </button>
      {open && (
        <div className="use-menu" role="menu" aria-label="What the model is for">
          <UseList onPick={(r) => { setOpen(false); onPick(r); }} />
        </div>
      )}
    </div>
  );
}
