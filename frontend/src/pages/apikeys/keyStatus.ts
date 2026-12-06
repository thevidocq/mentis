import type { ApiKey } from "../../api/types";

const DAY = 24 * 3600 * 1000;
export const SOON_DAYS = 14;

/** The status pill of a key: label and tone. An active key expiring within two weeks is a warning. */
export function keyStatus(k: ApiKey, now = Date.now()): { label: string; tone: "ok" | "warn" | "danger" | "" } {
  if (k.status === "revoked") return { label: "Revoked", tone: "danger" };
  if (k.status === "expired") return { label: "Expired", tone: "danger" };
  if (k.status === "suspended") return { label: "Suspended", tone: "warn" };
  const days = Math.ceil((new Date(k.expires_at).getTime() - now) / DAY);
  if (days <= SOON_DAYS) return { label: days <= 1 ? "Expires tomorrow" : `Expires in ${days} days`, tone: "warn" };
  return { label: "Active", tone: "ok" };
}

/** "Today 18:41", "Yesterday", "2 Dec", or "Never". */
export function lastUsed(iso: string | null, now = new Date()): string {
  if (!iso) return "Never";
  const d = new Date(iso);
  const day = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(now) - day(d)) / DAY);
  if (diff <= 0) return `Today ${d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`;
  if (diff === 1) return "Yesterday";
  return d.toLocaleDateString([], { day: "numeric", month: "short", ...(d.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}) });
}

export function scopeLabels(k: ApiKey, labels: Record<string, string>): string {
  return k.scopes.map((s) => labels[s] ?? s).join(" · ");
}

export function customersLabel(k: ApiKey): string {
  if (k.kind === "platform") return "Platform";
  if (k.all_customers) return "All customers, also future";
  return k.customers.map((t) => t.name).join(", ") || "—";
}
