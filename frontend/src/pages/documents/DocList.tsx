import { type ReactNode, useMemo, useState } from "react";
import type { DocDraft, DocSummary } from "../../api/types";
import { Icon } from "../../components/Icon";
import { Modal } from "../../components/Modal";
import { docTitle, isBusy, sizeText, unitText, versionState } from "./status";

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
  if (!d.active) return `v${d.latest.version} · ${new Date(d.latest.uploaded_at).toLocaleDateString()}`;
  // A newer version waiting (approval, processing, failed): both, so "To approve" is not read as about the one in use.
  return d.latest.id !== d.active.id ? `v${v.version} in use · v${d.latest.version} new` : `v${v.version}${pages}`;
}

/** The table's cells (0.9.5): version, size and state apart, as the list's meta line puts them together on phones. */
function versionText(d: DocSummary): string {
  const v = d.active ?? d.latest;
  return d.active && d.latest.id !== d.active.id ? `v${v.version} in use · v${d.latest.version} new` : `v${v.version}`;
}
function sizeCell(d: DocSummary): string {
  const v = d.active ?? d.latest;
  return v.stats?.pages ? unitText(v.file_type, v.stats.pages) : sizeText(v.size_bytes);
}
function stateCell(d: DocSummary): { label: string; tone: string } {
  const a = attention(d);
  if (a) return a;
  if (d.active) return { label: "In use", tone: "ok" };
  return { label: versionState(d.latest).label, tone: "" };
}
const dayText = (iso: string) => new Date(iso).toLocaleDateString();

/** Documents in the order the list shows them with no search or filter: Needs attention, In use, Not in use, each by name
 * (a document page's previous and next, 0.9.5). */
export function listOrder(docs: DocSummary[]): DocSummary[] {
  const sorted = [...docs].sort((a, b) => a.name.localeCompare(b.name));
  return [...sorted.filter((d) => attention(d)), ...sorted.filter((d) => !attention(d) && d.active), ...sorted.filter((d) => !attention(d) && !d.active)];
}

/** A version that can be approved or rejected from the list: read, and waiting for approval. */
export const waiting = (d: DocSummary) => d.latest.approval === "pending" && d.latest.status === "ready";

export const failedNow = (d: DocSummary) => d.latest.status === "failed";

export type BulkAction = "approve" | "reject" | "retry" | "delete";

/** The list keeps its shape while it loads and while statuses change (no jump under the pointer):
 * search and filters are there from the start, and every row of "Needs attention" keeps room for
 * its checkbox, so a row that becomes selectable (processed, failed) or stops being so stays put. */
export function DocList({ docs, selected, onSelect, onBulk, loading = false, drafts = [], onDraft, toolbarEnd }: {
  docs: DocSummary[]; selected: string | null; onSelect: (id: string) => void;
  onBulk?: (action: BulkAction, versionIds: string[]) => Promise<void>; loading?: boolean;
  drafts?: DocDraft[]; onDraft?: (id: string) => void;   // new documents being written (0.9.0)
  toolbarEnd?: ReactNode;                          // at the end of the search and filters row (0.9.5)
}) {
  const [q, setQ] = useState("");
  const [category, setCategory] = useState<string>("");  // "" all, "-" none, else that category
  const categories = useMemo(() => [...new Set(docs.map((d) => d.category).filter((c): c is string => !!c))]
    .sort((a, b) => a.localeCompare(b)), [docs]);
  const inCategory = (c: string | null | undefined) => !category || (category === "-" ? !c : c === category);
  const [filter, setFilter] = useState<Filter>("all");
  const [picked, setPicked] = useState<Set<string>>(new Set()); // version ids
  const [busy, setBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const review = docs.filter((d) => attention(d)).length;

  const groups = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const shown = docs.filter((d) => (!needle || d.name.toLowerCase().includes(needle)) && inCategory(d.category))
      .sort((a, b) => a.name.localeCompare(b.name));
    const need = shown.filter((d) => attention(d));
    const inUse = shown.filter((d) => !attention(d) && d.active);
    const other = shown.filter((d) => !attention(d) && !d.active);
    const out: { label: string; items: DocSummary[] }[] = [];
    if (filter !== "in_use" && need.length) out.push({ label: "Needs attention", items: need });
    if (filter !== "review" && inUse.length) out.push({ label: "In use", items: inUse });
    if (filter === "all" && other.length) out.push({ label: "Not in use", items: other });
    return out;
  }, [docs, q, filter, category]); // inCategory reads category
  const needle = q.trim().toLowerCase();
  const shownDrafts = filter === "all" ? drafts.filter((d) => (!needle || d.title.toLowerCase().includes(needle)) && inCategory(d.category)) : [];

  // Only versions still waiting (or failed) and shown stay selected after a reload or a search.
  // Two separate selections: waiting versions (approve, reject) and failed ones (retry, delete).
  const shownDocs = groups.flatMap((g) => g.items);
  const pending = shownDocs.filter(waiting);
  const chosen = pending.filter((d) => picked.has(d.latest.id));
  const all = pending.length > 0 && chosen.length === pending.length;
  const failedDocs = shownDocs.filter(failedNow);
  const chosenFailed = failedDocs.filter((d) => picked.has(d.latest.id));
  const allFailed = failedDocs.length > 0 && chosenFailed.length === failedDocs.length;
  const toggle = (id: string) => setPicked((p) => { const n = new Set(p); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const setMany = (ids: string[], on: boolean) => setPicked((p) => { const n = new Set(p); ids.forEach((id) => (on ? n.add(id) : n.delete(id))); return n; });
  async function run(action: BulkAction) {
    const list = action === "retry" || action === "delete" ? chosenFailed : chosen;
    if (!onBulk || !list.length) return;
    setBusy(true);
    try {
      await onBulk(action, list.map((d) => d.latest.id));
      setMany(list.map((d) => d.latest.id), false);
    } finally {
      setBusy(false);
      setConfirmDelete(false);
    }
  }

  return (
    <>
      <div className="doc-toolbar">
      <label className="doc-search">
        <Icon name="search" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search documents" aria-label="Search documents" />
      </label>
      <div className="doc-filter" role="tablist" aria-label="Filter documents">
        {([["all", "All"], ["in_use", "In use"], ["review", `To review${review ? ` · ${review}` : ""}`]] as [Filter, string][]).map(([k, label]) => (
          <button key={k} role="tab" aria-selected={filter === k} className={filter === k ? "on" : ""} onClick={() => setFilter(k)}>{label}</button>
        ))}
      </div>
      {categories.length > 0 && (
        <label className="doc-category-filter">
          <Icon name="tag" size={14} />
          <select className="input" value={category} onChange={(e) => setCategory(e.target.value)} aria-label="Category">
            <option value="">All categories</option>
            {categories.map((c) => <option key={c} value={c}>{c}</option>)}
            <option value="-">No category</option>
          </select>
        </label>
      )}
      {toolbarEnd}
      </div>
      <div className="doc-items" role="table" aria-label="Documents">
        <div className="doc-thead" role="row">
          <span role="columnheader">Name</span><span role="columnheader">Category</span><span role="columnheader">State</span>
          <span role="columnheader">Version</span><span role="columnheader">Size</span><span role="columnheader">Updated</span>
        </div>
        {shownDrafts.length > 0 && (
          <section aria-label="Drafts">
            <div className="doc-group">Drafts</div>
            {shownDrafts.map((d) => (
              <div key={d.id} className="doc-row">
                <button className={`doc-item${d.id === selected ? " on" : ""}`} aria-current={d.id === selected} onClick={() => onDraft?.(d.id)}>
                  <span className="doc-item-main"><Icon name="pencil" />
                  <span className="doc-item-text">
                    <span className="doc-item-name">{d.title || "Untitled"}</span>
                    <span className="doc-item-meta">{[d.category, `saved ${new Date(d.updated_at).toLocaleDateString()}`].filter(Boolean).join(" · ")}</span>
                  </span></span>
                  <span className="doc-cell">{d.category ?? "—"}</span>
                  <span className="doc-cell"><span className="doc-badge warn">Draft</span></span>
                  <span className="doc-cell">—</span><span className="doc-cell">—</span>
                  <span className="doc-cell">{dayText(d.updated_at)}</span>
                  <span className="doc-badge warn doc-badge-phone">Draft</span>
                </button>
              </div>
            ))}
          </section>
        )}
        {groups.length === 0 && !shownDrafts.length && <p className="muted small doc-empty">{loading ? "Loading documents…" : docs.length ? "No document matches."
          : "No documents yet. Upload procedures, escalation matrices and runbooks."}</p>}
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
            {onBulk && g.label === "Needs attention" && failedDocs.length > 0 && (
              <div className="doc-bulk">
                <label className="doc-bulk-all">
                  <input type="checkbox" checked={allFailed} aria-label="Select every failed version"
                    ref={(el) => { if (el) el.indeterminate = chosenFailed.length > 0 && !allFailed; }}
                    onChange={() => setMany(failedDocs.map((d) => d.latest.id), !allFailed)} />
                  <span>{chosenFailed.length ? `${chosenFailed.length} of ${failedDocs.length} failed selected` : `Select all failed (${failedDocs.length})`}</span>
                </label>
                {chosenFailed.length > 0 && (
                  <span className="doc-bulk-actions">
                    <button className="btn btn-sm btn-primary" disabled={busy} onClick={() => void run("retry")}><Icon name="refresh" />Retry {chosenFailed.length}</button>
                    <button className="btn btn-sm btn-danger" disabled={busy} onClick={() => setConfirmDelete(true)}><Icon name="trash" />Delete {chosenFailed.length}</button>
                  </span>
                )}
              </div>
            )}
            {g.items.map((d) => {
              const a = attention(d);
              const can = onBulk && (waiting(d) || failedNow(d));
              return (
                <div key={d.id} className={`doc-row${can || (onBulk && g.label === "Needs attention") ? " pickable" : ""}`}>
                  {can && (
                    <input type="checkbox" className="doc-pick" checked={picked.has(d.latest.id)} aria-label={`Select ${d.name} v${d.latest.version}`}
                      onChange={() => toggle(d.latest.id)} />
                  )}
                  <button className={`doc-item${d.id === selected ? " on" : ""}`} aria-current={d.id === selected} onClick={() => onSelect(d.id)}>
                    <span className="doc-item-main"><Icon name={d.link ? "link" : d.authored ? "pencil" : "file"} />
                    <span className="doc-item-text">
                      <span className="doc-item-name">{docTitle(d)}</span>
                      <span className="doc-item-meta">{d.category ? `${d.category} · ${meta(d)}` : meta(d)}</span>
                    </span></span>
                    <span className="doc-cell">{d.category ?? "—"}</span>
                    <span className="doc-cell"><span className={`doc-badge ${stateCell(d).tone}`}>{stateCell(d).label}</span></span>
                    <span className="doc-cell">{versionText(d)}</span>
                    <span className="doc-cell">{sizeCell(d)}</span>
                    <span className="doc-cell">{dayText(d.latest.uploaded_at)}</span>
                    {a && <span className={`doc-badge ${a.tone} doc-badge-phone`}>{a.label}</span>}
                  </button>
                </div>
              );
            })}
          </section>
        ))}
      </div>
      {confirmDelete && (
        <Modal danger title={`Delete ${chosenFailed.length} failed ${chosenFailed.length === 1 ? "version" : "versions"}?`} onClose={() => setConfirmDelete(false)}
          footer={<><button className="btn" onClick={() => setConfirmDelete(false)}>Cancel</button>
            <button className="btn btn-danger" disabled={busy} onClick={() => void run("delete")}>
              {busy ? <span className="spinner" aria-hidden="true" /> : <Icon name="trash" />}Delete {chosenFailed.length}</button></>}>
          <p style={{ margin: 0 }}>The failed versions are deleted; a document with no other version is deleted with them. Versions in use do not change. This cannot be undone.</p>
        </Modal>
      )}
    </>
  );
}
