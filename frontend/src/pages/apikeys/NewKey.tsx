import { FormEvent, useState } from "react";
import { api, errorText } from "../../api/client";
import type { ApiKeyCreated, ApiKeyOptions } from "../../api/types";
import { Icon } from "../../components/Icon";
import { Modal } from "../../components/Modal";

/** The New API key dialog, then the key, shown once. */
export function NewKey({ options, onClose, onCreated }: { options: ApiKeyOptions; onClose: () => void; onCreated: () => void }) {
  const tenantKey = options.kind === "tenant";
  const [name, setName] = useState("");
  const [all, setAll] = useState(false);
  const [ids, setIds] = useState<string[]>(options.customers.length === 1 ? [options.customers[0].id] : []);
  const [scopes, setScopes] = useState<string[]>(tenantKey ? ["chat:ask"] : []);
  const [days, setDays] = useState(options.lifetimes.includes(90) ? 90 : options.lifetimes[0]);
  const [ips, setIps] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [created, setCreated] = useState<ApiKeyCreated | null>(null);
  const [copied, setCopied] = useState(false);

  const toggle = (list: string[], id: string) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api<ApiKeyCreated>("/api-keys", { method: "POST", body: {
        name, scopes, days, all_customers: tenantKey && all, customer_ids: tenantKey && !all ? ids : [],
        allowed_ips: ips.split(/[\s,]+/).filter(Boolean),
      } });
      setCreated(r);
      onCreated();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  if (created) {
    return (
      <Modal title="API key created" onClose={onClose} footer={<button className="btn btn-primary" onClick={onClose}>Done</button>}>
        <div className="notice" role="alert"><Icon name="alert" />Copy it now: it will not be shown again.</div>
        <div className="row" style={{ gap: 8, flexWrap: "nowrap" }}>
          <input className="input mono" readOnly value={created.token} aria-label="API key" style={{ flex: 1, minWidth: 0 }}
            onFocus={(e) => e.target.select()} />
          <button className="btn" onClick={() => navigator.clipboard?.writeText(created.token).then(() => setCopied(true)).catch(() => undefined)}>
            <Icon name={copied ? "check" : "copy"} />{copied ? "Copied" : "Copy"}</button>
        </div>
        <p className="muted small" style={{ margin: 0 }}>Send it in the header <span className="mono">Authorization: Bearer &lt;key&gt;</span>. Examples in Help › API.</p>
      </Modal>
    );
  }

  return (
    <Modal title="New API key" onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" form="new-key" disabled={busy}>Create key</button></>}>
      <form id="new-key" className="stack" onSubmit={submit}>
        <label className="field">Name<input className="input" value={name} onChange={(e) => setName(e.target.value)} required minLength={2} maxLength={80}
          placeholder={tenantKey ? "ServiceNow ITSM" : "SIEM log collector"} autoFocus /></label>
        {tenantKey && <CustomerTicks options={options} all={all} setAll={setAll} ids={ids} toggle={(id) => setIds(toggle(ids, id))} />}
        <fieldset className="field" style={{ border: 0, padding: 0, margin: 0 }}>
          <legend style={{ padding: 0, marginBottom: 6 }}>Permissions</legend>
          <div className="stack" style={{ gap: 8 }}>
            {options.scopes.map((s) => (
              <label key={s.id} className="check" style={{ alignItems: "flex-start" }}>
                <input type="checkbox" checked={scopes.includes(s.id)} onChange={() => setScopes(toggle(scopes, s.id))} />
                <span><strong>{s.label}</strong><br /><span className="muted small">{s.description}</span></span>
              </label>
            ))}
          </div>
        </fieldset>
        <div className="row" style={{ gap: 12, alignItems: "flex-start" }}>
          <label className="field" style={{ flex: 1 }}>Expires in
            <select className="input" value={days} onChange={(e) => setDays(Number(e.target.value))}>
              {options.lifetimes.map((d) => <option key={d} value={d}>{d === 365 ? "1 year" : `${d} days`}</option>)}
            </select>
          </label>
          <label className="field" style={{ flex: 1 }}>Allowed IPs (optional)
            <input className="input mono" value={ips} onChange={(e) => setIps(e.target.value)} placeholder="10.20.0.0/24" />
          </label>
        </div>
        <span className="muted small">Leave Allowed IPs empty to accept calls from anywhere. Separate several with commas.</span>
        {error && <div className="error" role="alert">{error}</div>}
      </form>
    </Modal>
  );
}

/** The customers of a tenant key: all (also future, when its creator has them all) or ticked, with a search when many. */
function CustomerTicks({ options, all, setAll, ids, toggle }: {
  options: ApiKeyOptions; all: boolean; setAll: (v: boolean) => void; ids: string[]; toggle: (id: string) => void;
}) {
  const [q, setQ] = useState("");
  const many = options.customers.length > 8;
  const needle = q.trim().toLowerCase();
  const shown = options.customers.filter((t) => !needle || t.name.toLowerCase().includes(needle));
  return (
    <fieldset className="field tenant-picker">
      <legend>Customers {all ? "(all)" : `(${ids.length} selected)`}</legend>
      {options.all_customers && (
        <label className="check all-customers">
          <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />
          <span><strong>All my customers, also future ones</strong></span>
        </label>
      )}
      {!all && many && (
        <input className="input" type="search" placeholder="Search customers…" aria-label="Search customers" value={q} onChange={(e) => setQ(e.target.value)} />
      )}
      {!all && (
        <div className={many ? "tenant-picker-list" : undefined}>
          {shown.map((t) => (
            <label key={t.id} className="check">
              <input type="checkbox" checked={ids.includes(t.id)} onChange={() => toggle(t.id)} />
              {t.is_general ? <span>{t.name} <span className="muted small">(manage it: upload documents)</span></span> : t.name}
            </label>
          ))}
          {shown.length === 0 && <span className="muted small">No customer matches.</span>}
        </div>
      )}
      <span className="muted small">Questions also read the General Knowledge Base, as in the chat.</span>
    </fieldset>
  );
}
