import { FormEvent, useCallback, useEffect, useState } from "react";
import { api, errorText } from "../../api/client";
import { Icon } from "../../components/Icon";
import { PageHead } from "../../layouts/AdminShell";
import { SearchSettings } from "./SearchSettings";

interface Missing { id: string; name: string; in_use: boolean }
interface Reindex { status: "queued" | "running" | "done" | "failed"; done?: number; total?: number; error?: string | null; finished_at?: string; blocking?: boolean; paused?: string; active?: boolean; missing?: Missing[] | null }
interface EmbeddingState {
  url: string;
  model: string;
  api_key_set: boolean;
  indexed_model: string | null;
  indexed_dim: number | null;
  reindex_needed: boolean;
  reindex: Reindex | null;
  reranker?: { enabled: boolean; reachable?: boolean; model?: string | null; candidates?: number };
  reprocess: Reindex | null;
  index: { collections: number; points: number; without_keywords?: number } | null;
}

export function EmbeddingSettings() {
  const [state, setState] = useState<EmbeddingState | null>(null);
  const [url, setUrl] = useState("");
  const [model, setModel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const s = await api<EmbeddingState>("/platform/embedding");
      setState(s);
      return s;
    } catch (e) {
      setMsg({ ok: false, text: errorText(e) });
      return null;
    }
  }, []);

  useEffect(() => {
    void load().then((s) => { if (s) { setUrl(s.url); setModel(s.model); } });
  }, [load]);

  // "active" from the server: a job left "running" by a worker that stopped does not block the buttons.
  const busyJob = (j?: Reindex | null) => !!j && (j.active ?? (j.status === "queued" || j.status === "running"));
  const running = busyJob(state?.reindex) || busyJob(state?.reprocess);
  useEffect(() => {
    if (!running) return;
    const id = setInterval(() => void load(), 3000);
    return () => clearInterval(id);
  }, [running, load]);

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      const body: Record<string, string> = { url, model };
      if (apiKey) body.api_key = apiKey;
      await api("/platform/embedding", { method: "PUT", body });
      setApiKey("");
      await load();
      setMsg({ ok: true, text: "Saved." });
    } catch (err) {
      setMsg({ ok: false, text: errorText(err) });
    } finally {
      setBusy(false);
    }
  }

  async function test() {
    setBusy(true);
    setMsg(null);
    try {
      const r = await api<{ ok: boolean; dimensions?: number; model?: string; error?: string }>("/platform/embedding/test", { method: "POST" });
      setMsg(r.ok ? { ok: true, text: `Working: ${r.model} returns ${r.dimensions}-dimension vectors.` } : { ok: false, text: r.error ?? "Test failed." });
    } catch (err) {
      setMsg({ ok: false, text: errorText(err) });
    } finally {
      setBusy(false);
    }
  }

  async function start(job: "reindex" | "reprocess", missingOnly = false) {
    setMsg(null);
    try {
      await api(`/platform/embedding/${job}${missingOnly ? "?missing=true" : ""}`, { method: "POST" });
      await load();
    } catch (err) {
      setMsg({ ok: false, text: errorText(err) });
    }
  }

  if (!state) return <><PageHead title="Embedding and Qdrant" narrow />{msg && <div className="page-body narrow"><div className="error" role="alert">{msg.text}</div></div>}</>;
  const r = state.reindex;

  return (
    <>
      <PageHead title="Embedding and Qdrant" narrow>
        {state.reindex_needed ? <span className="pill warn">Reindex needed</span> : <span className="pill ok">Index up to date</span>}
      </PageHead>
      <div className="page-body narrow">
        <p className="muted" style={{ margin: 0 }}>
          Every document chunk is turned into a vector by the embedding model and stored in Qdrant, one collection per customer.
          Any OpenAI-compatible embeddings endpoint works: the local TEI container (default), Ollama, vLLM or a cloud provider.
        </p>

        {state.reindex_needed && (
          <div className="notice" style={{ borderColor: "var(--warn)" }}>
            The model changed from <strong>{state.indexed_model}</strong> to <strong>{state.model}</strong>. Vectors from different models cannot be mixed:
            uploads fail until you reindex.
          </div>
        )}

        <form className="card" onSubmit={save}>
          <div className="card-head"><h2>Embedding service</h2></div>
          <div className="card-body stack">
            <label className="field">Endpoint URL (OpenAI-compatible, up to /v1)
              <input className="input" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="http://embeddings/v1" />
            </label>
            <div className="row" style={{ alignItems: "flex-end" }}>
              <label className="field" style={{ flex: 1, minWidth: 220 }}>Model
                <input className="input" value={model} onChange={(e) => setModel(e.target.value)} placeholder="BAAI/bge-m3" />
              </label>
              <label className="field" style={{ flex: 1, minWidth: 220 }}>API key (optional)
                <input className="input" type="password" value={apiKey} onChange={(e) => setApiKey(e.target.value)} autoComplete="new-password"
                  placeholder={state.api_key_set ? "Stored — leave empty to keep" : "Not needed for the local service"} />
              </label>
            </div>
            <div className="row">
              <button className="btn btn-primary" disabled={busy}>Save</button>
              <button type="button" className="btn" onClick={test} disabled={busy}>Test connection</button>
            </div>
            {msg && <div className={msg.ok ? "notice" : "error"} role="status">{msg.text}</div>}
          </div>
        </form>

        <section className="card">
          <div className="card-head"><h2 style={{ flex: 1 }}>Vector index</h2>
            <button className="btn btn-sm" onClick={() => void start("reprocess")} disabled={running || state.reindex_needed || !!state.reindex?.blocking}
              title="Read every document again from its original file with the current readers"><Icon name="refresh" />Reprocess all documents</button>
            <button className="btn btn-sm" onClick={() => void start("reindex")} disabled={running}><Icon name="refresh" />Reindex everything</button>
          </div>
          <div className="card-body stack" style={{ gap: 8 }}>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(0, 1fr))", gap: 14 }}>
              <div><div className="muted small">Indexed with</div>{state.indexed_model ?? "—"}{state.indexed_dim ? ` (${state.indexed_dim} dims)` : ""}</div>
              <div><div className="muted small">Collections</div>{state.index ? state.index.collections : "Qdrant not reachable"}</div>
              <div><div className="muted small">Vectors</div>{state.index ? state.index.points : "—"}</div>
            </div>
            <div className="small">
              <span className="muted">Reranker: </span>
              {!state.reranker?.enabled ? "off (answers use the hybrid search order)"
                : state.reranker.reachable ? `${state.reranker.model ?? "on"} · reads the ${state.reranker.candidates} best passages of each question (or as many as an answer keeps, if more; see Search)`
                : "on, but not answering: answers use the hybrid search order until it is back"}
            </div>
            {!!state.index?.without_keywords && (
              <div className="notice small" role="status">
                {state.index.without_keywords} of {state.index.collections} customer collections have no keyword (BM25) vectors yet: they are
                searched by meaning only. Run <strong>Reindex everything</strong> once to add them.
              </div>
            )}
            {r && <JobLine label="Last reindex" job={r} />}
            {!!r?.missing?.length && !running && (
              <div className="notice small stack" style={{ gap: 6 }} role="status">
                <span>
                  {r.missing.length === 1 ? "1 document" : `${r.missing.length} documents`} could not be indexed (the embedding
                  service did not answer in time): <strong>{r.missing.map((m) => m.name).join(", ")}</strong>.{" "}
                  {r.missing.some((m) => m.in_use)
                    ? "Some are in use, so answers stay paused until they are indexed."
                    : "None is in use: answers go on, and these documents are indexed when you index them again."}
                </span>
                <span><button className="btn btn-sm" onClick={() => void start("reindex", true)}><Icon name="refresh" />Index the missing documents</button></span>
              </div>
            )}
            {state.reprocess && <JobLine label="Last reprocessing" job={state.reprocess} />}
            <span className="muted small">
              <strong>Reindex everything</strong> rebuilds every collection from the stored text (after an embedding model change); answers pause until it finishes, so none comes from a half-built index.{" "}
              <strong>Reprocess all documents</strong> reads every document again from its original file with the current readers (after an upgrade that improves them); documents stay in answers meanwhile and approvals do not change.
            </span>
          </div>
        </section>
        <SearchSettings />
      </div>
    </>
  );
}


/** One background job (reindex or reprocessing): a spinner and a progress bar while it runs. */
function JobLine({ label, job }: { label: string; job: Reindex }) {
  const active = job.active ?? (job.status === "queued" || job.status === "running");
  const stuck = !active && (job.status === "queued" || job.status === "running");
  const pct = job.total ? Math.round(((job.done ?? 0) / job.total) * 100) : 0;
  return (
    <div className="small job-line" aria-live="polite">
      <div className="job-head">
        {active && <span className="spinner" aria-hidden="true" />}
        <span>{label}: <strong>{stuck ? "interrupted" : active ? (job.status === "queued" ? "waiting to start" : "running") : job.status}</strong>
          {job.total != null && ` · ${job.done ?? 0} of ${job.total} versions`}
          {active && job.total ? ` (${pct}%)` : ""}
          {active && job.paused ? " · paused while new uploads are processed" : ""}
          {job.finished_at && !active && ` · finished ${new Date(job.finished_at).toLocaleString()}`}
        </span>
      </div>
      {active && job.total != null && job.total > 0 && (
        <div className="job-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}>
          <div style={{ width: `${Math.max(pct, 2)}%` }} />
        </div>
      )}
      {stuck && <div className="error">It stopped without finishing (the worker restarted): start it again.</div>}
      {job.error && <div className="error">{job.error}</div>}
    </div>
  );
}
