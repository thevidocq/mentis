import { useEffect, useState } from "react";
import { api, errorText } from "../api/client";
import type { Tenant } from "../api/types";

export const PASSAGES_MIN = 3;
export const PASSAGES_MAX = 50; // backend: models/tenant.py CHAT_PASSAGES_RANGE (0.9.9; 20 before)

/** Passages read per answer: empty = platform default. Saved when the field loses focus. */
export function PassagesField({ value, fallback, onSave }: { value: number | null; fallback: number; onSave: (v: number | null) => void }) {
  const [text, setText] = useState(value == null ? "" : String(value));
  useEffect(() => setText(value == null ? "" : String(value)), [value]);
  const n = text.trim() === "" ? null : Number(text);
  const invalid = n !== null && (!Number.isInteger(n) || n < PASSAGES_MIN || n > PASSAGES_MAX);
  return (
    <div>
      <label className="field" style={{ maxWidth: 260 }}>Passages read per answer
        <input className="input" type="number" min={PASSAGES_MIN} max={PASSAGES_MAX} value={text} placeholder={`${fallback} (platform default)`}
          onChange={(e) => setText(e.target.value)}
          onBlur={() => { if (!invalid && n !== value) onSave(n); }} />
      </label>
      <div className="muted small">
        How many document passages the AI reads to answer ({PASSAGES_MIN}–{PASSAGES_MAX}). More helps questions that ask several things at once or need long procedures; fewer keeps answers focused, faster and cheaper. Empty: platform default ({fallback}).
        The reranker always reads at least this many passages.
      </div>
      {invalid && <div className="error small">Enter a number from {PASSAGES_MIN} to {PASSAGES_MAX}, or leave it empty.</div>}
    </div>
  );
}

/** The same field for a Super Admin in a customer's LLM dialog (Platform › Tenants): reads and saves the tenant itself. */
export function TenantPassages({ tenantId }: { tenantId: string }) {
  const [tenant, setTenant] = useState<Tenant | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api<Tenant>(`/tenants/${tenantId}`).then(setTenant).catch((e) => setError(errorText(e))); }, [tenantId]);
  if (error) return <div className="error small">{error}</div>;
  if (!tenant) return null;
  return (
    <PassagesField value={tenant.settings.chat_passages ?? null} fallback={tenant.chat_passages_default ?? 8}
      onSave={(v) => {
        setError(null);
        api<Tenant>(`/tenants/${tenantId}`, { method: "PATCH", body: { settings: { chat_passages: v } } })
          .then(setTenant).catch((e) => setError(errorText(e)));
      }} />
  );
}
