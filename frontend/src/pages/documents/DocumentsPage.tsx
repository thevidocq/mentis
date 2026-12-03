import { DragEvent, lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, apiUpload, errorText } from "../../api/client";
import type { DocDraft, DocSummary } from "../../api/types";
import { Icon } from "../../components/Icon";
import { guardLeave } from "../../components/leaveGuard";
import { AddDocumentMenu } from "./AddDocumentMenu";
import { AddLinkDialog } from "./AddLinkDialog";
import { DocDetail } from "./DocDetail";
import { DownloadMenu } from "./DownloadMenu";
import { DocList, listOrder, type BulkAction } from "./DocList";
import { DocOverview } from "./DocOverview";
import { createMoves } from "./moves";
import { docTitle, isBusy } from "./status";
import { FormPicker } from "./write/FormPicker";
import type { WriteTarget } from "./write/WritePane";

// The editor (TipTap) loads only when a document is written or edited.
const WritePane = lazy(() => import("./write/WritePane").then((m) => ({ default: m.WritePane })));
import "./documents.css";

const ACCEPT = ".pdf,.docx,.pptx,.xlsx,.md,.markdown,.txt,.json,.csv,.tsv,.yaml,.yml,.png,.jpg,.jpeg";

interface Props {
  tenantId: string;
  title: string;
  scopeName?: string;   // the customer's name, for the overview
  previewBase?: string; // kept for the old preview route
  general?: boolean;    // the General Knowledge Base
}

/** Documents, one page (0.9.5): one bar on top; below it the overview and the list, or the open document or the editor at full width. */
export function DocumentsPage({ tenantId, title, scopeName = "this customer", general = false }: Props) {
  const base = `/tenants/${tenantId}/documents`;
  const [docs, setDocs] = useState<DocSummary[] | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [uploads, setUploads] = useState<{ name: string; error?: string; done?: boolean }[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [adding, setAdding] = useState(false);
  const [picking, setPicking] = useState(false);
  const [drafts, setDrafts] = useState<DocDraft[]>([]);
  const [params, setParams] = useSearchParams();
  const input = useRef<HTMLInputElement>(null);

  // Polling and user actions both reload: only the latest reload may write.
  const seq = useRef(0);
  const load = useCallback(async () => {
    const mine = ++seq.current;
    try {
      const [list, ds] = await Promise.all([api<DocSummary[]>(base), api<DocDraft[]>(`${base}/drafts`).catch(() => null)]);
      if (mine !== seq.current) return;
      setDocs(list);
      if (ds) setDrafts(ds);
      setRefreshKey((k) => k + 1);
      setLoadError(null);
    } catch (e) {
      if (mine === seq.current) setLoadError(errorText(e));
    }
  }, [base]);
  useEffect(() => { void load(); }, [load]);

  const busy = (docs ?? []).some((d) => isBusy(d.latest));
  useEffect(() => {
    if (!busy) return;
    let stop = false;
    let timer: ReturnType<typeof setTimeout>;
    const tick = () => { timer = setTimeout(() => void load().finally(() => { if (!stop) tick(); }), 3000); };
    tick();
    return () => { stop = true; clearTimeout(timer); };
  }, [busy, load]);

  // An upload leaves the notice once its document has finished processing.
  useEffect(() => {
    const finished = (name: string) => (docs ?? []).some((d) => d.name.toLowerCase() === name.toLowerCase() && !isBusy(d.latest));
    setUploads((u) => (u.some((x) => x.done && finished(x.name)) ? u.filter((x) => !(x.done && finished(x.name))) : u));
  }, [docs]);

  // Approve or reject several waiting versions, or retry or delete several failed ones, at once:
  // each one with the usual rules, reported apart.
  const [bulkNote, setBulkNote] = useState<{ ok: boolean; text: string } | null>(null);
  async function bulk(action: BulkAction, versionIds: string[]) {
    setBulkNote(null);
    try {
      const r = await api<{ done: string[]; failed: { document: string | null; version: number | null; error: string }[] }>(
        `${base}/versions/bulk`, { method: "POST", body: { action, version_ids: versionIds } });
      const verb = { approve: "approved", reject: "rejected", retry: "queued again", delete: "deleted" }[action];
      const failed = r.failed.map((f) => `${f.document ?? "a version"}${f.version ? ` v${f.version}` : ""}: ${f.error}`);
      setBulkNote({ ok: failed.length === 0, text: `${r.done.length} ${r.done.length === 1 ? "version" : "versions"} ${verb}.`
        + (failed.length ? ` Not ${verb}: ${failed.join(" · ")}` : "") });
    } catch (e) {
      setBulkNote({ ok: false, text: errorText(e) });
    }
    await load();
  }

  // Selected document: in the address (?doc=); none = the overview.
  const wanted = params.get("doc");
  const doc = docs?.find((d) => d.id === wanted) ?? null;
  // A move after awaiting (an upload, a link, publishing) never undoes where the person went meanwhile (0.9.3).
  const movesRef = useRef<ReturnType<typeof createMoves> | null>(null);
  const goTo = useRef((id: string | null) => setParams(id ? { doc: id } : {}, { replace: !id }));
  goTo.current = (id: string | null) => setParams(id ? { doc: id } : {}, { replace: !id });
  movesRef.current ??= createMoves((id) => goTo.current(id));
  const select = (id: string | null) => movesRef.current!.move(id);
  const selectLater = () => movesRef.current!.later();
  // Moving within the page while a document is being written asks first if changes are unsaved (0.9.1).
  const go = (id: string | null) => guardLeave(() => select(id));

  // Writing in Mentis (0.9.0), in the address too: ?write=new&form=…, ?write=draft&draft=…, ?write=edit&doc=….
  const write = params.get("write");
  const writeForm = params.get("form") ?? "blank";
  const writeDraft = params.get("draft");
  const target = useMemo<WriteTarget | null>(() => (
    write === "new" ? { kind: "new", form: writeForm }
      : write === "draft" && writeDraft ? { kind: "draft", id: writeDraft }
        : write === "edit" && wanted ? { kind: "edit", docId: wanted } : null
  ), [write, writeForm, writeDraft, wanted]);
  const startWriting = (t: WriteTarget) => guardLeave(() => { movesRef.current!.mark(); setParams(
    t.kind === "new" ? { write: "new", form: t.form } : t.kind === "draft" ? { write: "draft", draft: t.id } : { write: "edit", doc: t.docId }); });
  // Closing the editor moves at once (to the document, or the list); a new document opens once the
  // list knows it, unless the person went elsewhere meanwhile.
  async function doneWriting(published: { docId?: string; versionId?: string } | null) {
    select(published?.docId ?? (target?.kind === "edit" ? target.docId : null));
    const then = selectLater();
    await load();
    if (published?.versionId && !published.docId) {
      const list = await api<DocSummary[]>(base).catch(() => null);
      const d = list?.find((x) => x.latest.id === published.versionId);
      if (d) then(d.id);
    }
  }

  async function upload(files: File[], documentId?: string) {
    const then = selectLater();
    setUploads(files.map((f) => ({ name: f.name })));
    let last: string | null = null;
    for (let i = 0; i < files.length; i++) {
      const form = new FormData();
      form.append("file", files[i]);
      if (documentId) form.append("document_id", documentId);
      try {
        const v = await apiUpload<{ id: string }>(base, form);
        last = v.id;
        setUploads((u) => u.map((x, j) => (j === i ? { ...x, done: true } : x)));
      } catch (e) {
        setUploads((u) => u.map((x, j) => (j === i ? { ...x, error: errorText(e) } : x)));
      }
    }
    await load();
    // A single new document: open it.
    if (!documentId && files.length === 1 && last) {
      const list = await api<DocSummary[]>(base).catch(() => null);
      const d = list?.find((x) => x.latest.id === last);
      if (d) then(d.id);
    }
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    if (e.dataTransfer.files.length) void upload(Array.from(e.dataTransfer.files));
  }

  // One page (0.9.5): the documents (overview, list) or, full width, the open document or the editor, under one bar.
  const order = useMemo(() => listOrder(docs ?? []), [docs]);
  const at = doc ? order.findIndex((d) => d.id === doc.id) : -1;
  const prev = at > 0 ? order[at - 1] : null;
  const next = at >= 0 && at < order.length - 1 ? order[at + 1] : null;
  const away = !!(target || doc);   // the list stays mounted (search, filters, selections kept) and hidden
  const writingTitle = target?.kind === "edit" ? docTitle(doc ?? { name: "Document" }) : target ? "Write a new document" : "";

  return (
    <div className={`docs-page${away ? " has-selection" : ""}`}>
      <header className="docs-bar">
        {away ? (
          <>
            <nav className="docs-crumbs" aria-label="Breadcrumb">
              <button type="button" className="docs-crumb-home" onClick={() => go(null)}><Icon name="chevronLeft" size={16} />{title}</button>
              {target ? <><span className="docs-crumb-sep">/</span><span className="docs-crumb-here">{writingTitle}</span></>
                : doc && <>
                  {doc.category && <><span className="docs-crumb-sep">/</span><span className="muted">{doc.category}</span></>}
                  <span className="docs-crumb-sep">/</span><span className="docs-crumb-here">{docTitle(doc)}</span>
                </>}
            </nav>
            {doc && !target && at >= 0 && (
              <div className="docs-step">
                <button type="button" className="icon-btn" aria-label="Previous document" disabled={!prev} onClick={() => prev && go(prev.id)}><Icon name="chevronLeft" size={16} /></button>
                <span className="muted small">{at + 1} of {order.length}</span>
                <button type="button" className="icon-btn" aria-label="Next document" disabled={!next} onClick={() => next && go(next.id)}><Icon name="chevronRight" size={16} /></button>
              </div>
            )}
          </>
        ) : (
          <>
            <h1>{title} {docs && <span className="muted">{docs.length}</span>}</h1>
            <div className="docs-bar-actions">
              {!!docs?.length && (
                <DownloadMenu label="All" compact title="Download every document in use (ZIP)" onError={(m) => setExportError(m)}
                  paths={{ original: `${base}/export?format=original`, md: `${base}/export?format=md`, json: `${base}/export?format=json` }} />
              )}
              <AddDocumentMenu onUpload={() => guardLeave(() => input.current?.click())} onLink={() => guardLeave(() => setAdding(true))}
                onWrite={() => guardLeave(() => setPicking(true))} />
            </div>
          </>
        )}
        <input ref={input} type="file" accept={ACCEPT} multiple hidden onChange={(e) => {
          const files = e.target.files ? Array.from(e.target.files) : [];
          e.target.value = "";
          if (files.length) void upload(files);
        }} />
      </header>

      {(uploads.length > 0 || loadError || exportError || bulkNote) && (
        <div className="docs-notices">
          {uploads.length > 0 && (
            <div className="doc-uploads">
              {uploads.map((u, i) => (
                <div key={i} className="doc-upload">
                  <span style={{ color: u.error ? "var(--danger)" : u.done ? "var(--ok)" : "var(--muted)", display: "flex" }}><Icon name={u.error ? "alert" : u.done ? "check" : "clock"} size={14} /></span>
                  <span className="doc-upload-name">{u.name}</span>
                  <span className={u.error ? "error" : "muted"}>{u.error ?? (u.done ? "processing" : "uploading…")}</span>
                </div>
              ))}
            </div>
          )}
          {loadError && <div className="error doc-error" role="alert">{loadError}</div>}
          {exportError && <div className="error doc-error" role="alert">{exportError}</div>}
          {bulkNote && <div className={bulkNote.ok ? "notice doc-error" : "error doc-error"} role="status">{bulkNote.text}</div>}
        </div>
      )}

      <div className="docs-home" hidden={away} aria-label="Documents"
        data-drag={dragging} onDragOver={(e) => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={onDrop}>
        {general && (
          <div className="doc-note" role="note" title="These documents are used in the answers of every customer. Never put customer names, contacts, systems or other customer context here. Every new version needs approval.">
            <Icon name="book" size={14} /><span><strong>General knowledge only</strong>: playbooks and best practices for every customer, never customer context. New versions need approval.</span>
          </div>
        )}
        {docs && docs.length === 0 && !drafts.some((d) => !d.document_id) ? (
          <div className="doc-pad doc-notready">
            <Icon name="upload" size={26} />
            <p><strong>Add the first document</strong><br /><span className="muted">Upload PDF, Word, Excel, PowerPoint, Markdown, JSON, CSV, YAML or pictures, add a web page, or write the document here: procedures, escalation matrices, runbooks, detection rules. Macro-enabled or password-protected files are refused.</span></p>
            <div className="row" style={{ gap: 8, justifyContent: "center" }}>
              <AddDocumentMenu onUpload={() => input.current?.click()} onLink={() => setAdding(true)} onWrite={() => setPicking(true)} />
            </div>
          </div>
        ) : (
          <DocOverview base={base} scope={title === "Documents" ? scopeName : title} refreshKey={refreshKey} onOpen={(id) => select(id)}>
            {(docs || !loadError) && (
              <section className="doc-list" aria-label="Documents">
                <DocList docs={docs ?? []} loading={!docs}
                  selected={target ? (target.kind === "draft" ? target.id : target.kind === "edit" ? target.docId : null) : doc?.id ?? null}
                  onSelect={(id) => go(id)} onBulk={bulk}
                  drafts={drafts.filter((d) => !d.document_id)} onDraft={(id) => startWriting({ kind: "draft", id })}
                  toolbarEnd={<span className="doc-drop-hint muted small">Drop files here · the same name adds a new version</span>} />
              </section>
            )}
          </DocOverview>
        )}
      </div>

      {target ? (
        <Suspense fallback={<section className="doc-detail"><div className="doc-pad muted">Loading the editor…</div></section>}>
          <WritePane key={JSON.stringify(target)} base={base} scope={title === "Documents" ? scopeName : title} target={target} onDone={(p) => void doneWriting(p)}
            onSaved={() => void load()} />
        </Suspense>
      ) : doc ? (
        <DocDetail key={doc.id} base={base} doc={doc} refreshKey={refreshKey} onChanged={() => void load()}
          onDeleted={() => { select(null); void load(); }} onBack={() => select(null)}
          onNewVersion={(f, id) => void upload([f], id)} onEdit={() => startWriting({ kind: "edit", docId: doc.id })} />
      ) : null}
      {picking && (
        <FormPicker onClose={() => setPicking(false)} onPick={(form) => { setPicking(false); startWriting({ kind: "new", form }); }} />
      )}
      {adding && (
        <AddLinkDialog base={base} onClose={() => setAdding(false)} onAdded={async (versionId) => {
          setAdding(false);
          const then = selectLater();
          await load();
          const list = await api<DocSummary[]>(base).catch(() => null);
          const d = list?.find((x) => x.latest.id === versionId);
          if (d) then(d.id);
        }} />
      )}
    </div>
  );
}
