import { useCallback, useEffect, useMemo, useState } from "react";
import { api, errorText } from "../../api/client";
import type { ApiKey, ApiKeyOptions } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { Icon } from "../../components/Icon";
import { Modal } from "../../components/Modal";
import { PageHead } from "../../layouts/AdminShell";
import { customersLabel, keyStatus, lastUsed, scopeLabels } from "./keyStatus";
import { NewKey } from "./NewKey";

/** API keys (0.11.0): one page for all the customers of a Tenant Admin; platform keys for Super Admins. */
export function ApiKeys() {
  const { user: me } = useAuth();
  const isSuper = me?.role === "super_admin";
  const [keys, setKeys] = useState<ApiKey[]>([]);
  const [options, setOptions] = useState<ApiKeyOptions | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [revoking, setRevoking] = useState<ApiKey | null>(null);

  const load = useCallback(() => {
    Promise.all([api<ApiKey[]>("/api-keys"), api<ApiKeyOptions>("/api-keys/options")])
      .then(([k, o]) => { setKeys(k); setOptions(o); })
      .catch((e) => setError(errorText(e)));
  }, []);
  useEffect(load, [load]);

  // Labels of every permission, the other kind's too (a Super Admin sees tenant keys).
  const labels = useMemo(() => ({
    "chat:ask": "Ask", "chat:read": "Read chats", "documents:read": "Read documents", "documents:write": "Upload documents",
    "status:read": "Service status", "logs:read": "Logs", "customers:read": "Read customers", "customers:write": "Manage customers",
  } as Record<string, string>), []);

  async function revoke(k: ApiKey) {
    try { await api(`/api-keys/${k.id}/revoke`, { method: "POST" }); setRevoking(null); load(); }
    catch (e) { setRevoking(null); setError(errorText(e)); }
  }

  return (
    <>
      <PageHead title="API keys" wide>
        <span className="muted">{keys.filter((k) => k.status === "active").length} active</span>
        <button className="btn btn-primary spacer" onClick={() => setCreating(true)} disabled={!options}><Icon name="plus" />New API key</button>
      </PageHead>
      <div className="page-body wide">
        <p className="muted small" style={{ margin: 0 }}>
          {isSuper
            ? "Platform keys let other products read service status and logs, and manage customers. They never reach customer documents or chats. You also see the Tenant Admins' keys here, to revoke one if needed."
            : "Keys let other products (SOAR, ticketing, document sync) use Mentis on your customers. A key never has more than you: only your customers, only the permissions you tick."}
        </p>
        {error && <div className="error">{error}</div>}
        <div className="table-wrap">
          <table className="aligned">
            <colgroup><col style={{ width: "20%" }} /><col style={{ width: "20%" }} /><col /><col style={{ width: "12%" }} /><col style={{ width: "11%" }} /><col style={{ width: "14%" }} /><col style={{ width: 70 }} /></colgroup>
            <thead><tr><th>Name</th><th>Customers</th><th>Permissions</th><th>Last used</th><th>Expires</th><th>Status</th><th style={{ textAlign: "right" }}>Revoke</th></tr></thead>
            <tbody>
              {keys.map((k) => {
                const s = keyStatus(k);
                return (
                  <tr key={k.id}>
                    <td><strong>{k.name}</strong><div className="muted small mono">{k.prefix}…</div>
                      {isSuper && k.created_by && <div className="muted small">{k.created_by}</div>}</td>
                    <td>{customersLabel(k)}</td>
                    <td>{scopeLabels(k, labels)}{k.allowed_ips.length > 0 && <div className="muted small">From {k.allowed_ips.join(", ")}</div>}</td>
                    <td className="muted" title={k.last_used_ip ?? undefined}>{lastUsed(k.last_used_at)}</td>
                    <td className="muted">{new Date(k.expires_at).toLocaleDateString()}</td>
                    <td><span className={`pill ${s.tone}`} title={k.status === "suspended" ? "Its creator is disabled or no longer in that role" : undefined}>{s.label}</span></td>
                    <td><div className="actions">
                      <button className="icon-btn danger" aria-label={`Revoke ${k.name}`} title="Revoke" disabled={k.status === "revoked"}
                        onClick={() => setRevoking(k)}><Icon name="trash" /></button>
                    </div></td>
                  </tr>
                );
              })}
              {keys.length === 0 && <tr><td colSpan={7} className="muted">No API keys yet.</td></tr>}
            </tbody>
          </table>
        </div>
      </div>

      {creating && options && <NewKey options={options} onClose={() => setCreating(false)} onCreated={load} />}
      {revoking && (
        <Modal danger title={`Revoke ${revoking.name}?`} onClose={() => setRevoking(null)}
          footer={<><button className="btn" onClick={() => setRevoking(null)}>Cancel</button>
            <button className="btn btn-danger" onClick={() => void revoke(revoking)}><Icon name="trash" />Revoke key</button></>}>
          <p style={{ margin: 0 }}>Every product using <strong>{revoking.prefix}…</strong> stops at its next call. This cannot be undone: make a new key to connect it again.</p>
        </Modal>
      )}
    </>
  );
}
