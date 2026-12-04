import { useEffect, useState } from "react";
import { Icon, type IconName } from "../../components/Icon";

/** One "Add document" button with its ways in: upload, link, write (0.9.0). `icon`: a square "+" only, named on hover (the page bar, 0.9.14). */
export function AddDocumentMenu({ onUpload, onLink, onWrite, icon = false }: { onUpload: () => void; onLink: () => void; onWrite: () => void; icon?: boolean }) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    const close = () => setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("click", close);
    window.addEventListener("keydown", esc);
    return () => { window.removeEventListener("click", close); window.removeEventListener("keydown", esc); };
  }, [open]);
  const item = (icon: IconName, label: string, hint: string, run: () => void) => (
    <button type="button" role="menuitem" onClick={() => { setOpen(false); run(); }}>
      <Icon name={icon} />
      <span className="stack" style={{ gap: 0 }}><span>{label}</span><span className="muted small">{hint}</span></span>
    </button>
  );
  return (
    <div className="menu-wrap add-doc">
      <button type="button" className={icon ? "icon-btn add-doc-icon" : "btn btn-primary"} aria-haspopup="menu" aria-expanded={open}
        aria-label={icon ? "Add document" : undefined} title={icon ? "Add document" : undefined}
        onClick={(e) => { e.stopPropagation(); setOpen((o) => !o); }}>
        {icon ? <Icon name="plus" size={18} /> : <><Icon name="plus" />Add document<Icon name="chevronDown" size={14} /></>}
      </button>
      {open && (
        <div className="menu menu-left" role="menu" onClick={(e) => e.stopPropagation()}>
          {item("upload", "Upload files", "PDF, Word, Excel, Markdown… or drop them on the page", onUpload)}
          {item("link", "Add from link", "A web page, checked for changes", onLink)}
          {item("pencil", "Write a new document", "Title, category and content, in Mentis", onWrite)}
        </div>
      )}
    </div>
  );
}
