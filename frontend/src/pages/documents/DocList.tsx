import { useMemo, useState } from "react";
import type { DocSummary } from "../../api/types";
import { Icon } from "../../components/Icon";
import { isBusy, unitText } from "./status";

type Filter = "all" | "in_use" | "review";

/** What a document needs from its admin, if anything (shown as a quiet badge). */
export function attention(d: DocSummary): { label: string; tone: "fail" | "warn" | "run" } | null {
  const v = d.latest;
  if (v.status === "failed") return { label: "Failed", tone: "fail" };
  if (isBusy(v)) return { label: "Processing", tone: "run" };
  if (v.approval === "pending") return { label: "To approve", tone: "warn" };
  if (d.link?.status === "error") return { label: "Link not read", tone: "fail" };
  return null;
}

function meta(d: DocSummary): string {
  const v = d.active ?? d.latest;
  const pages = v.stats?.pages ? ` · ${unitText(v.file_type, v.stats.pages)}` : "";
  return d.active ? `v${v.version}${pages}` : `v${d.latest.version} · ${new Date(d.latest.uploaded_at).toLocaleDateString()}`;
}

/** A version that can be approved or rejected from the list: read, and waiting for approval. */
export const waiting = (d: DocSummary) => d.latest.approval === "pending" && d.latest.status === "ready";

export type BulkAction = "approve" | "reject";

export function DocList({ docs, selected, onSelect, onOverview, onBulk }: {
  docs: DocSummary[]; selected: string | null; onSelect: (id: string) => void; onOverview: () => void;
  onBulk?: (action: BulkAction, versionIds: string[]) => Promise<void>;
}) {
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [picked, setPicked] = useState<Set<string>>(new Set()); // version ids
  const [busy, setBusy] = useState(false);
  const review = docs.filter((d) => attention(d)).length;

  const groups = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const shown = docs.filter((d) => !needle || d.name.toLowerCase().includes(needle))
      .sort((a, b) => a.name.localeCompare(b.name));
    const need = shown.filter((d) => attention(d));
    const inUse = shown.filter((d) => !attention(d) && d.active);
    const other = shown.filter((d) => !attention(d) && !d.active);
    const out: { label: string; items: DocSummary[] }[] = [];
    if (filter !== "in_use" && need.length) out.push({ label: "Needs attention", items: need });
    if (filter !== "review" && inUse.length) out.push({ label: "In use", items: inUse });
    if (filter === "all" && other.length) out.push({ label: "Not in use", items: other });
    return out;
  }, [docs, q, filter]);

  // Only versions still waiting (and shown) stay selected after a reload or a search.
  const pending = groups.flatMap((g) => g.items).filter(waiting);
  const chosen = pending.filter((d) => picked.has(d.latest.id));
  const all = pending.length > 0 && chosen.length === pending.length;
  const toggle = (id: string) => setPicked((p) => { const n = new Set(p); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  async function run(action: BulkAction) {
    if (!onBulk || !chosen.length) return;
    setBusy(true);
    try {
      await onBulk(action, chosen.map((d) => d.latest.id));
      setPicked(new Set());
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <label className="doc-search">
        <Icon name="search" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search documents" aria-label="Search documents" />
      </label>
      <div className="doc-filter" role="tablist" aria-label="Filter documents">
        {([["all", "All"], ["in_use", "In use"], ["review", `To review${review ? ` · ${review}` : ""}`]] as [Filter, string][]).map(([k, label]) => (
          <button key={k} role="tab" aria-selected={filter === k} className={filter === k ? "on" : ""} onClick={() => setFilter(k)}>{label}</button>
        ))}
      </div>
      <div className="doc-items">
        {docs.length > 0 && (
          <button className={`doc-item doc-overview-link${selected ? "" : " on"}`} aria-current={!selected} onClick={onOverview}>
            <Icon name="bars" /><span className="doc-item-text"><span className="doc-item-name">Overview</span></span>
          </button>
        )}
        {groups.length === 0 && <p className="muted small doc-empty">{docs.length ? "No document matches." : "No documents yet. Upload procedures, escalation matrices and runbooks."}</p>}
        {groups.map((g) => (
          <section key={g.label} aria-label={g.label}>
            <div className="doc-group">{g.label}</div>
            {onBulk && g.label === "Needs attention" && pending.length > 0 && (
              <div className="doc-bulk">
                <label className="doc-bulk-all">
                  <input type="checkbox" checked={all} aria-label="Select every version waiting for approval"
                    ref={(el) => { if (el) el.indeterminate = chosen.length > 0 && !all; }}
                    onChange={() => setPicked(all ? new Set() : new Set(pending.map((d) => d.latest.id)))} />
                  <span>{chosen.length ? `${chosen.length} of ${pending.length} selected` : `Select all to approve (${pending.length})`}</span>
                </label>
                {chosen.length > 0 && (
                  <span className="doc-bulk-actions">
                    <button className="btn btn-sm btn-primary" disabled={busy} onClick={() => void run("approve")}>Approve {chosen.length}</button>
                    <button className="btn btn-sm" disabled={busy} onClick={() => void run("reject")}>Reject {chosen.length}</button>
                  </span>
                )}
              </div>
            )}
            {g.items.map((d) => {
              const a = attention(d);
              const can = onBulk && waiting(d);
              return (
                <div key={d.id} className={`doc-row${can ? " pickable" : ""}`}>
                  {can && (
                    <input type="checkbox" className="doc-pick" checked={picked.has(d.latest.id)} aria-label={`Select ${d.name} v${d.latest.version}`}
                      onChange={() => toggle(d.latest.id)} />
                  )}
                  <button className={`doc-item${d.id === selected ? " on" : ""}`} aria-current={d.id === selected} onClick={() => onSelect(d.id)}>
                    <Icon name={d.link ? "link" : "file"} />
                    <span className="doc-item-text">
                      <span className="doc-item-name">{d.name}</span>
                      <span className="doc-item-meta">{meta(d)}</span>
                    </span>
                    {a && <span className={`doc-badge ${a.tone}`}>{a.label}</span>}
                  </button>
                </div>
              );
            })}
          </section>
        ))}
      </div>
    </>
  );
}
