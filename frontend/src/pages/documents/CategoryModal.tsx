import { useEffect, useState } from "react";
import { api, errorText } from "../../api/client";
import { Modal } from "../../components/Modal";

/** The category of any document: one of those in use for the customer, a new one, or none (0.9.0). */
export function CategoryModal({ base, docId, current, onClose, onDone }: {
  base: string; docId: string; current: string | null | undefined; onClose: () => void; onDone: () => void;
}) {
  const [value, setValue] = useState(current ?? "");
  const [categories, setCategories] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api<string[]>(`${base}/categories`).then(setCategories).catch(() => undefined); }, [base]);
  async function save() {
    setBusy(true); setError(null);
    try {
      await api(`${base}/${docId}/category`, { method: "PATCH", body: { category: value.trim() || null } });
      onDone();
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  }
  return (
    <Modal title="Category" onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Cancel</button>
        <button className="btn btn-primary" disabled={busy} onClick={() => void save()}>Save</button></>}>
      <label className="field">Category (empty: none)
        <input className="input" autoFocus value={value} maxLength={80} list="doc-category-options" placeholder="None"
          onChange={(e) => setValue(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") void save(); }} />
        <datalist id="doc-category-options">{categories.map((c) => <option key={c} value={c} />)}</datalist>
      </label>
      <p className="muted small" style={{ margin: "8px 0 0" }}>Pick one already used for this customer or type a new one. The list of documents can show one category at a time.</p>
      {error && <div className="error" role="alert" style={{ marginTop: 8 }}>{error}</div>}
    </Modal>
  );
}
