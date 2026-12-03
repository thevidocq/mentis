import { useState } from "react";
import { Icon } from "../../../components/Icon";
import { Modal } from "../../../components/Modal";
import { FORMS, type FormKey } from "./forms";

/** "Write a new document": the starting form (0.9.0). */
export function FormPicker({ onPick, onClose }: { onPick: (form: FormKey) => void; onClose: () => void }) {
  const [form, setForm] = useState<FormKey>("blank");
  return (
    <Modal title="Write a new document" onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Cancel</button>
        <button className="btn btn-primary" onClick={() => onPick(form)}>Continue</button></>}>
      <p className="muted small" style={{ margin: "0 0 12px" }}>Every document has a title, a category and its content. The form only gives a first outline: you can change everything.</p>
      <div className="form-grid" role="radiogroup" aria-label="Form">
        {FORMS.map((f) => (
          <button key={f.key} type="button" role="radio" aria-checked={form === f.key} className={`form-card${form === f.key ? " on" : ""}`}
            onClick={() => setForm(f.key)} onDoubleClick={() => onPick(f.key)}>
            <Icon name={f.icon} size={18} />
            <strong>{f.label}</strong>
            <span>{f.hint}</span>
          </button>
        ))}
      </div>
    </Modal>
  );
}
