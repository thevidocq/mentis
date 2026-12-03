import { useEffect, useRef, useState } from "react";
import { api, errorText } from "../../../api/client";
import type { DocDraft, WrittenContent } from "../../../api/types";
import { Icon } from "../../../components/Icon";
import { Modal } from "../../../components/Modal";
import { formOf } from "./forms";
import { MarkdownEditor } from "./MarkdownEditor";
import "./write.css";

/** What the pane writes: a new document from a form, a saved draft, or the next version of a written document. */
export type WriteTarget = { kind: "new"; form: string } | { kind: "draft"; id: string } | { kind: "edit"; docId: string };

interface Loaded {
  title: string;
  category: string;
  content: string;
  form: string;
  docId: string | null;       // a written document: Publish makes its next version
  version: number | null;     // the version Edit started from
  draftId: string | null;
}

interface Props {
  base: string;                                   // /tenants/{id}/documents
  scope: string;                                  // the customer, as shown
  target: WriteTarget;
  onDone: (published: { docId?: string; versionId?: string } | null) => void;  // null: closed without publishing
}

/** The document being written in Mentis: title, category and content, then Save draft or Publish.
 * Publishing makes a version like an upload (processing, approval, Versions, restore); a draft is
 * never used in answers (0.9.0). */
export function WritePane({ base, scope, target, onDone }: Props) {
  const [doc, setDoc] = useState<Loaded | null>(null);
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState("");
  const [note, setNote] = useState("");
  const [categories, setCategories] = useState<string[]>([]);
  const content = useRef("");
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState<"save" | "publish" | "discard" | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [leaving, setLeaving] = useState<"cancel" | "discard" | null>(null);

  useEffect(() => {
    let stale = false;
    async function load(): Promise<Loaded> {
      if (target.kind === "new") {
        return { title: "", category: "", content: formOf(target.form).content, form: target.form, docId: null, version: null, draftId: null };
      }
      if (target.kind === "draft") {
        const d = await api<DocDraft>(`${base}/drafts/${target.id}`);
        if (d.document_id) {
          const w = await api<WrittenContent>(`${base}/${d.document_id}/written`);
          return { title: d.title, category: d.category ?? "", content: d.content ?? "", form: d.form, docId: d.document_id, version: w.version, draftId: d.id };
        }
        return { title: d.title, category: d.category ?? "", content: d.content ?? "", form: d.form, docId: null, version: null, draftId: d.id };
      }
      const w = await api<WrittenContent>(`${base}/${target.docId}/written`);
      return { title: w.title, category: w.category ?? "", content: w.content, form: "blank", docId: target.docId, version: w.version, draftId: w.draft_id };
    }
    load().then((l) => {
      if (stale) return;
      content.current = l.content;
      setDoc(l); setTitle(l.title); setCategory(l.category);
    }).catch((e) => { if (!stale) setError(errorText(e)); });
    api<string[]>(`${base}/categories`).then((c) => { if (!stale) setCategories(c); }).catch(() => undefined);
    return () => { stale = true; };
  }, [base, target]);

  // Leaving the page with unsaved changes asks the browser's own question.
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  if (!doc) {
    return <section className="doc-detail"><div className="doc-pad">{error ? <div className="error" role="alert">{error}</div> : <span className="muted">Loading…</span>}</div></section>;
  }
  const editing = doc.docId !== null;
  const nextVersion = editing ? `v${(doc.version ?? 0) + 1}` : "v1";

  async function saveDraft() {
    if (!doc) return;
    setBusy("save"); setError(null);
    const body = { title, category: category || null, content: content.current, form: doc.form, document_id: doc.docId };
    try {
      const d = doc.draftId
        ? await api<DocDraft>(`${base}/drafts/${doc.draftId}`, { method: "PUT", body })
        : await api<DocDraft>(`${base}/drafts`, { method: "POST", body });
      setDoc({ ...doc, draftId: d.id });
      setDirty(false);
      setSaved(new Date(d.updated_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  }

  async function publish() {
    if (!doc) return;
    setBusy("publish"); setError(null);
    const body = { title, category: category || null, content: content.current, note: note.trim() || null,
      draft_id: editing ? null : doc.draftId };
    try {
      const v = await api<{ id: string }>(editing ? `${base}/${doc.docId}/written` : `${base}/written`, { method: "POST", body });
      setDirty(false);
      onDone({ docId: doc.docId ?? undefined, versionId: v.id });
    } catch (e) {
      setError(errorText(e));
      setBusy(null);
    }
  }

  async function discardDraft() {
    if (!doc?.draftId) return;
    setBusy("discard"); setError(null);
    try {
      await api(`${base}/drafts/${doc.draftId}`, { method: "DELETE" });
      setDirty(false);
      onDone(null);
    } catch (e) {
      setError(errorText(e));
      setBusy(null);
    }
  }

  const empty = !title.trim() || !content.current.trim();
  return (
    <section className="doc-detail write-pane" aria-label={editing ? `Edit ${doc.title}` : "Write a new document"}>
      <header className="doc-head">
        <div className="doc-head-text">
          <div className="doc-head-title">
            <h2 className="doc-title">{editing ? `Edit ${doc.title}` : "New document"}</h2>
            <span className="doc-status warn"><i />{doc.draftId ? "Draft" : "Not saved"}</span>
          </div>
          <div className="doc-facts">
            <span>{scope}</span>
            <span>{editing ? `The version in use stays until you publish ${nextVersion}` : "Not used in answers until you publish it"}</span>
            {saved && !dirty && <span>Draft saved {saved}</span>}
          </div>
        </div>
        <div className="doc-actions">
          <button className="btn" disabled={busy !== null} onClick={() => (dirty ? setLeaving("cancel") : onDone(null))}>Close</button>
          <button className="btn" disabled={busy !== null || !dirty && !!doc.draftId} onClick={() => void saveDraft()}>
            {busy === "save" ? <span className="spinner" aria-hidden="true" /> : null}Save draft
          </button>
          <button className="btn btn-primary" disabled={busy !== null || empty} title={empty ? "A title and some content are needed" : undefined}
            onClick={() => void publish()}>
            {busy === "publish" ? <span className="spinner" aria-hidden="true" /> : <Icon name="upload" />}Publish {nextVersion}
          </button>
        </div>
      </header>
      <div className="write-body">
        {error && <div className="error" role="alert">{error}</div>}
        <div className="write-fields">
          <label className="field write-title">Title
            <input className="input" value={title} maxLength={150} autoFocus={!editing} placeholder="Reset the password of a locked user"
              onChange={(e) => { setTitle(e.target.value); setDirty(true); }} />
          </label>
          <label className="field">Category
            <input className="input" value={category} maxLength={80} list="doc-categories" placeholder="None"
              onChange={(e) => { setCategory(e.target.value); setDirty(true); }} />
            <datalist id="doc-categories">{categories.map((c) => <option key={c} value={c} />)}</datalist>
          </label>
        </div>
        <div className="field">Content
          <MarkdownEditor initial={doc.content} label="Content" onChange={(md) => { content.current = md; setDirty(true); }} />
        </div>
        <div className="write-foot">
          {editing && (
            <label className="field write-note">What changed (optional, shown in Versions)
              <input className="input" value={note} maxLength={500} placeholder="Edited in Mentis" onChange={(e) => setNote(e.target.value)} />
            </label>
          )}
          {doc.draftId && (
            <button className="btn btn-sm write-discard" disabled={busy !== null} onClick={() => setLeaving("discard")}>
              <Icon name="trash" />Discard draft
            </button>
          )}
        </div>
      </div>
      {leaving && (
        <Modal danger={leaving === "discard"} title={leaving === "discard" ? "Discard this draft?" : "Close without saving?"} onClose={() => setLeaving(null)}
          footer={<>
            <button className="btn" onClick={() => setLeaving(null)}>Keep writing</button>
            {leaving === "cancel"
              ? <button className="btn btn-danger" onClick={() => onDone(null)}>Close without saving</button>
              : <button className="btn btn-danger" disabled={busy !== null} onClick={() => void discardDraft()}><Icon name="trash" />Discard draft</button>}
          </>}>
          <p style={{ margin: 0 }}>{leaving === "discard"
            ? `The draft is deleted. ${editing ? "The version in use does not change." : "Nothing was published."} This cannot be undone.`
            : "The changes since the last save are lost. Save draft keeps them for later."}</p>
        </Modal>
      )}
    </section>
  );
}
